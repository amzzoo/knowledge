"""Summarize one server TCP stream per session. Python 3, standard library."""
import bisect
import csv
import sys
from collections import defaultdict


def peak(t, data, width):
    """Maximum rolling Mbps with linear interpolation between observations."""
    def at(x):
        i = min(len(t) - 1, max(1, bisect.bisect_left(t, x)))
        return data[i-1] + (data[i] - data[i-1]) * (x-t[i-1]) / (t[i]-t[i-1])

    if t[-1] - t[0] < width:
        return ''
    return round(max((at(x+width) - at(x)) * 8e-6 / width
                     for s in t for x in (s, s-width)
                     if t[0] <= x <= t[-1]-width), 2)


def summarize(rows):
    t, ack, q, ret = zip(*rows)
    if len(t) < 2 or any(y <= x for x, y in zip(t, t[1:])):
        raise ValueError('Need ordered samples with distinct times')
    for counter in (ack, ret):
        if any(y < x for x, y in zip(counter, counter[1:])):
            raise ValueError('Counter reset or mixed connections')
    if min(q) < 0:
        raise ValueError('Negative queue')
    duration = t[-1]-t[0]
    high = longest = run = 0
    for a, b, n in zip(t, t[1:], q):
        if b-a > 0.6:
            raise ValueError('Sampling gap over 600 ms. Split this session.')
        if n >= 500000:
            high += b-a
            run += b-a
            longest = max(longest, run)
        else:
            run = 0
    return [round(duration, 2), round((ack[-1]-ack[0])*8e-6/duration, 2),
            peak(t, ack, 3), peak(t, ack, 10), max(q),
            round(100*high/duration, 1), round(longest, 2), ret[-1]-ret[0]]


if __name__ == '__main__':
    groups = defaultdict(list)
    with open(sys.argv[1], newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            groups[r['id']].append((float(r['seconds']), int(r['acked']),
                                    int(r['notsent']), int(r['retrans_bytes'])))
    out = csv.writer(sys.stdout, lineterminator='\n')
    out.writerow(['id', 'seconds', 'avg_Mbps', 'best3_Mbps', 'best10_Mbps',
                  'peak_notsent_B', 'high_pct', 'longest_high_s', 'retrans_B'])
    for key, samples in groups.items():
        out.writerow([key] + summarize(samples))
