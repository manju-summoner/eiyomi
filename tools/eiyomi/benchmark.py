"""Speed of the Python eiyomi: loading and the time of a reading.

    python tools/eiyomi/benchmark.py

Each measurement, and each set of words, runs in a process of its own (this script
started again with --scenario), so the caches start empty and every word is read for the
first time (a word is measured once, whatever its case). The words are those of the C#
benchmark (csharp/Eiyomi.Benchmarks), so the figures of the two can be compared:
  dataset  every 23rd word of data/dataset_relabeled.jsonl (5,116 words)
  eval     the words of data/eval (it.tsv, tech.tsv, unseen.tsv; 1,072 words)
Before measuring, every 23rd word from the 12th (the first 1,000) is read to warm up;
those words are not measured. The working set is read with the Windows API, and is left
out on other systems.
"""
from pathlib import Path
import json
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def working_set() -> int | None:
    if sys.platform != "win32":
        return None
    import ctypes
    import ctypes.wintypes as wt

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    k32 = ctypes.windll.kernel32
    k32.GetCurrentProcess.restype = wt.HANDLE
    k32.K32GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.POINTER(Counters), wt.DWORD]
    if not k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        return None
    return counters.WorkingSetSize


def dataset() -> list[str]:
    with open(ROOT / "data" / "dataset_relabeled.jsonl", encoding="utf-8") as f:
        return [json.loads(line)["word"] for line in f if line.strip()]


def measured(name: str, words: list[str]) -> list[str]:
    """The words of a set, each once whatever its case (the readings are cached by the
    lowercase word)."""
    if name == "dataset":
        out = words[::23]
    else:
        out = []
        for list_name in ("it", "tech", "unseen"):
            lines = (ROOT / "data" / "eval" / f"{list_name}.tsv").read_text(encoding="utf-8").splitlines()
            out += [line.split("\t")[0] for line in lines[1:] if line.strip()]
    # Not the words read to warm up, which are cached already.
    seen = {w.lower() for w in warm_up(words)}
    return [w for w in out if not (w.lower() in seen or seen.add(w.lower()))]


def warm_up(words: list[str]) -> list[str]:
    return words[11::23][:1000]


def scenario(name: str, set_name: str) -> None:
    before = working_set()
    start = time.perf_counter()
    import eiyomi

    # What the first reading loads (the model, the dictionary and the word sets made of it).
    eiyomi._engine()
    eiyomi._exceptions()
    eiyomi._bases()
    eiyomi._whole()
    eiyomi._capitals()
    load = (time.perf_counter() - start) * 1000
    if name == "load":
        after = working_set()
        memory = f"+{(after - before) / 1e6:.0f}" if before is not None and after is not None else "-"
        print(f"| import and load | {load:.0f} | {memory} |")
        return
    words = dataset()
    for w in warm_up(words):
        eiyomi.to_katakana(w)
        eiyomi.to_katakana(w, exceptions=False)
        eiyomi.read_word(w)
    label, f = {
        "tk": ("to_katakana", eiyomi.to_katakana),
        "tkn": ("to_katakana(exceptions=False)", lambda w: eiyomi.to_katakana(w, exceptions=False)),
        "rw": ("read_word", eiyomi.read_word),
    }[name]
    ws = measured(set_name, words)
    report(label, set_name, ws, f)
    if name == "tk":
        report("to_katakana (the same words again)", set_name, ws, f)


def report(label: str, set_name: str, words: list[str], f) -> None:
    times = []
    total = time.perf_counter()
    for w in words:
        t = time.perf_counter()
        f(w)
        times.append((time.perf_counter() - t) * 1000)
    total = (time.perf_counter() - total) * 1000
    times.sort()

    def p(q: float) -> float:
        return times[min(len(times) - 1, int(q * len(times)))]

    print(f"| {label} | {set_name} | {total / len(words):.3f} | {p(0.5):.3f} | {p(0.95):.3f} | "
          f"{p(0.99):.3f} | {times[-1]:.1f} |")


def run(name: str, set_name: str = "") -> str:
    result = subprocess.run([sys.executable, __file__, "--scenario", name, set_name],
                            capture_output=True, encoding="utf-8", check=True)
    return result.stdout.rstrip()


def main() -> None:
    if len(sys.argv) >= 3 and sys.argv[1] == "--scenario":
        sys.stdout.reconfigure(encoding="utf-8")
        scenario(sys.argv[2], sys.argv[3] if len(sys.argv) >= 4 else "")
        return
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"Python eiyomi, Python {sys.version.split()[0]}")
    print()
    print("| load | ms | working set MB |")
    print("|---|---|---|")
    for _ in range(3):
        print(run("load"))
    print()
    print("| function | words | mean ms | p50 ms | p95 ms | p99 ms | max ms |")
    print("|---|---|---|---|---|---|---|")
    # Three runs of each, as the figures of a run vary.
    for name in ("tk", "tkn", "rw"):
        for set_name in ("dataset", "eval"):
            for _ in range(3):
                print(run(name, set_name), flush=True)


if __name__ == "__main__":
    main()
