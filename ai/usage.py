"""按相邻用户消息之间的累计计数差值，离线统计单个 Codex 会话。"""
import argparse
import json


def intervals(lines):
    latest = start = stamp = None
    for line in lines:
        event = json.loads(line)
        p = event.get("payload") or {}
        if p.get("type") == "token_count" and p.get("info"):
            usage = p["info"].get("total_token_usage")
            if usage:
                latest = usage
        if p.get("type") != "message" or p.get("role") != "user":
            continue
        if stamp and start and latest and start is not latest:
            i, c, o, t = (latest[k] - start[k] for k in
                          ("input_tokens", "cached_input_tokens", "output_tokens", "total_tokens"))
            if 0 <= c <= i and o >= 0 and t == i + o:
                yield stamp, event["timestamp"], i - c, c, o, t
        stamp, start = event["timestamp"], latest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=argparse.FileType("r", encoding="utf-8"))
    print("开始 结束 非缓存输入 缓存输入 输出 总量")
    for row in intervals(parser.parse_args().log):
        print(*row)
