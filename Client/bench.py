# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#                                                                           #
#   OpenBench is a chess engine testing framework by Andrew Grant.          #
#   <https://github.com/AndyGrant/OpenBench>  <andrew@grantnet.us>          #
#                                                                           #
#   OpenBench is free software: you can redistribute it and/or modify       #
#   it under the terms of the GNU General Public License as published by    #
#   the Free Software Foundation, either version 3 of the License, or       #
#   (at your option) any later version.                                     #
#                                                                           #
#   OpenBench is distributed in the hope that it will be useful,            #
#   but WITHOUT ANY WARRANTY; without even the implied warranty of          #
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the           #
#   GNU General Public License for more details.                            #
#                                                                           #
#   You should have received a copy of the GNU General Public License       #
#   along with this program.  If not, see <http://www.gnu.org/licenses/>.   #
#                                                                           #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

# The sole purpose of this module is to invoke run_benchmark().
#
#   - binary   : Relative path to, and including, the Binary File
#   - threads  : Number of concurrent benches to run
#   - sets     : Number of times to repeat this experiment
#   - expected : None, or an expected value, which if not matched raises Exceptions
#
# run_benchmark() may raise utils.OpenBenchBadBenchException.
# An associated error message, including the binary name, is included

import os
import queue
import re
import threading

from concurrent.futures import ThreadPoolExecutor

## Local imports must only use "import x", never "from x import ..."

import utils

MAX_BENCH_TIME_SECONDS = 60

def parse_stream_output(stream):

    nps = bench = None # Search through output Stream
    for line in stream.decode('utf-8').strip().split('\n')[::-1]:

        # Convert non alpha-numerics to spaces
        line = re.sub(r'[^a-zA-Z0-9 ]+', ' ', line)

        # Multiple methods, including Ethereal and Stockfish
        nps_pattern   = r'(\d+\s+nps)|(nps\s+\d+)|(nodes second\s+\d+)'
        bench_pattern = r'(\d+\s+nodes)|(nodes\s+\d+)|(nodes searched\s+\d+)'

        # Search for and set only once the NPS and Bench values
        re_nps = re.search(r'\b(?:nps|nodes second)\s+\d+\b', line, re.IGNORECASE) or re.search(nps_pattern, line, re.IGNORECASE)
        re_bench = re.search(bench_pattern, line, re.IGNORECASE)

        # Set, but don't override
        if re_nps: nps = nps if nps else re_nps.group()
        if re_bench: bench = bench if bench else re_bench.group()

    # Parse out the integer portion from our matches
    nps   = int(re.search(r'\d+', nps  ).group()) if nps   else None
    bench = int(re.search(r'\d+', bench).group()) if bench else None
    return (bench, nps)

def single_core_bench(binary, outqueue, abort_flag):

    cmd = ['./%s' % (binary), 'bench']

    try: # Launch the bench and wait for results
        with utils.managed_process(cmd, abort_flag) as process:
            stdout, _ = process.communicate()
            outqueue.put(parse_stream_output(stdout))

    except Exception: # Signal an error with (None, None)
        outqueue.put((None, None))

def multi_core_bench(binary, threads):

    abort_flag = threading.Event()

    with ThreadPoolExecutor(max_workers=threads) as executor, utils.abort_on_exit(abort_flag) as outqueue:
        for ii in range(threads):
            outqueue.check_interrupt()
            executor.submit(single_core_bench, binary, outqueue, abort_flag)

        try:
            return [outqueue.get(timeout=MAX_BENCH_TIME_SECONDS) for ii in range(threads)]
        except queue.Empty:
            raise utils.OpenBenchBadBenchException('[%s] Bench Exceeded Max Duration' % (binary))

def run_benchmark(binary, threads, sets, expected=None):

    engine = os.path.basename(binary)

    benches, speeds = [], []
    for ii in range(sets):
        for bench, speed in multi_core_bench(binary, threads):
            benches.append(bench); speeds.append(speed)

    if None in benches or None in speeds:
        raise utils.OpenBenchBadBenchException('[%s] Failed to Execute Benchmark' % (engine))

    if len(set(benches)) != 1:
        raise utils.OpenBenchBadBenchException('[%s] Non-Deterministic Benches' % (engine))

    if expected and expected != benches[0]:
        raise utils.OpenBenchBadBenchException('[%s] Wrong Bench: %d' % (engine, benches[0]))

    return sum(speeds) // len(speeds), benches[0]
