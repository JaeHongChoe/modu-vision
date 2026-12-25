import os, sys, time
def guard(limit=40, wait=600):
    end = time.monotonic() + wait
    while os.getloadavg()[0] >= limit:
        if time.monotonic() > end:
            print("NOT RUN: load", os.getloadavg()); sys.exit(3)
        time.sleep(10)
    print("load at start", [round(x) for x in os.getloadavg()], flush=True)
