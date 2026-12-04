import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from protocol import Problem, encode
from rehearsal_demo import Rehearsal, sample_score
from session.http import serve_console
from sound.http import serve_sound


PAIR = {"low_key": "C4", "demo_key": "E4"}
OPENING = [("L", "press", "C4"), ("H", "press", "E4")]
SWAP = [("R1", "release", "C4"), ("L2", "press", "C4")]
TAIL = [("RH", "release", "E4"), ("RL", "release", "C4")]
CUT = [
    ("start", "L", 1, "L", None),
    ("end", "L", 1, "H", "demo_cut"),
    ("start", "H", 1, "H", None),
]
QUIET = CUT + [("end", "H", 1, "RH", "key_release")]


def equal(actual, expected):
    if actual != expected:
        raise AssertionError(f"Expected {expected!r}, got {actual!r}")


def reject(code, call, *args, **kwargs):
    try:
        call(*args, **kwargs)
    except Problem as error:
        equal(error.status, code)
    else:
        raise AssertionError(f"Expected HTTP {code}")


def edges(events):
    keys = ("kind", "touch_id", "segment_no", "action_id", "reason")
    return [tuple(event.get(key) for key in keys) for event in events]


def trace(events, expected):
    equal(edges(events), expected)
    active = None
    for number, event in enumerate(events, 1):
        equal(event["event_no"], number)
        segment = (event["touch_id"], event["segment_no"])
        if event["kind"] == "start":
            equal(active, None)
            active = segment
        else:
            equal(active, segment)
            active = None


def observed(snapshot):
    return {name: snapshot[name] for name in ("solo_policy", "resume_status", "events")}


def baseline(room):
    room.prepare("ordinary")
    reject(400, room.console, "POST", "/start", round_id="trial", console_id="desk",
           revision_id=sample_score()["revision_id"], solo_demo=PAIR)
    for action in OPENING + TAIL:
        room.accept(action, round_id="ordinary")
    counts = []
    for action, *_ in OPENING + TAIL:
        room.dispatch(action, round_id="ordinary")
        counts.append(sum(voice["status"] == "sounding"
                          for voice in room.snapshot("ordinary")["voices"]))
    equal(counts, [1, 2, 1, 0])
    review = room.close("ordinary", "ordinary-review")
    equal(edges(review["timeline"]), [
        ("start", "L", None, "L", None), ("start", "H", None, "H", None),
        ("end", "H", None, "RH", "key_release"), ("end", "L", None, "RL", "key_release"),
    ])
    print(encode({"mode": "ordinary", "sounding_counts": counts, "review": review}))


def trial(room, round_id, *, retouch, release_first):
    room.console("POST", "/start", round_id=round_id, console_id="desk",
                 revision_id=sample_score()["revision_id"], solo_demo=PAIR)
    actions = OPENING + (SWAP if retouch else []) + TAIL
    for action in actions:
        room.accept(action, round_id=round_id)
    room.dispatch("L", "H", round_id=round_id)
    snapshot = room.snapshot(round_id)
    trace(snapshot["events"], CUT)
    policy = snapshot["solo_policy"]
    if policy not in ("original", "current"):
        raise AssertionError(f"Unknown solo policy: {policy!r}")
    if release_first:
        room.dispatch("RL", round_id=round_id)
    room.dispatch("RH", round_id=round_id)
    after_demo = observed(room.snapshot(round_id))
    played = not retouch and not release_first
    waiting = retouch and not release_first and policy == "current"
    touch, segment = ("L2", 1) if retouch else ("L", 2)
    resume = ("start", touch, segment, "RH", None)
    trace(after_demo["events"], QUIET + ([resume] if played else []))
    expected_status = "played" if played else "skipped"
    if waiting:
        expected_status = "pending"
    equal(after_demo["resume_status"], expected_status)

    close_id = f"review-{round_id}"
    if retouch or not release_first:
        reject(409, room.close, round_id, close_id)
    room.restart()
    equal(observed(room.snapshot(round_id)), after_demo)
    if retouch:
        room.dispatch("L2", "R1", round_id=round_id)
    played = played or waiting
    after_delivery = room.snapshot(round_id)
    trace(after_delivery["events"], QUIET + ([resume] if played else []))
    equal(after_delivery["resume_status"], "played" if played else "skipped")
    room.dispatch("RL", round_id=round_id)
    final_edges = QUIET + ([resume, ("end", touch, segment, "RL", "key_release")] if played else [])
    final = observed(room.snapshot(round_id))
    review = room.close(round_id, close_id)
    trace(review["timeline"], final_edges)
    equal(review["timeline"], final["events"])
    equal(review["unheard_touches"], ["L2"] if retouch and not played else [])

    room.restart()
    room.dispatch("H", "RH", "L", "RL", round_id=round_id)
    equal(observed(room.snapshot(round_id)), final)
    equal(room.close(round_id, close_id), review)
    equal(room.console("GET", "/reviews", close_id=close_id), review)
    reject(409, room.accept, ("H", "press", "C4"), round_id=round_id)
    print(encode({"round_id": round_id, "policy": policy, "after_demo": after_demo["resume_status"],
                  "events": final["events"], "review": review}))
    return policy


def feature(room):
    score = room.console("POST", "/publish", **sample_score())
    room.console("POST", "/ready", console_id="desk", revision_id=score["revision_id"])
    policy = trial(room, "hold", retouch=False, release_first=False)
    equal(trial(room, "retouch", retouch=True, release_first=False), policy)
    equal(trial(room, "retouch-release", retouch=True, release_first=True), policy)
    equal(trial(room, "hold-release", retouch=False, release_first=True), policy)


def serve(host, port, directory):
    with serve_console(directory / "console.sqlite3", port, lambda: sound_url) as console:
        console_url = f"http://{host}:{console.server_port}"
        with serve_sound(directory / "sound.sqlite3", 0, console_url) as sound:
            sound_url = f"http://{host}:{sound.server_port}"
            health = encode({"ready": True, "sound_url": sound_url}).encode("utf-8")

            class Handler(console.RequestHandlerClass):
                def do_GET(self):
                    if self.path != "/health":
                        return super().do_GET()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(health)))
                    self.end_headers()
                    self.wfile.write(health)

            console.RequestHandlerClass = Handler
            peer = Thread(target=sound.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            peer.start()
            try:
                console.serve_forever(poll_interval=0.05)
            except KeyboardInterrupt:
                pass
            finally:
                sound.shutdown()
                peer.join()


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("baseline")
    commands.add_parser("feature")
    server = commands.add_parser("serve")
    server.add_argument("--host", required=True, choices=["127.0.0.1"])
    server.add_argument("--port", required=True, type=int)
    server.add_argument("--directory", type=Path, default=Path("."))
    args = parser.parse_args()
    if args.mode == "serve":
        serve(args.host, args.port, args.directory)
    else:
        with TemporaryDirectory(prefix="yuyin-solo-") as directory, Rehearsal(directory) as room:
            {"baseline": baseline, "feature": feature}[args.mode](room)


if __name__ == "__main__":
    main()
