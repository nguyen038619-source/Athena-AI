import contextlib
import hashlib
import io
from pathlib import Path
import random
import struct
import tempfile
import unittest
from unittest import mock
from teacher_model import package

TRAINED = package.load_adapter(package.ADAPTER)
WIDTH, ROWS = len(TRAINED["A"][0]), 12
ROW = WIDTH//256*210


def text(value): return struct.pack("<Q", len(value))+value


def reference(raw):
    """Unpack one block the way the format's own reader does it, step by step."""
    ql, qh, scales, step = raw[:128], raw[128:192], struct.unpack("<16b", raw[192:208]), struct.unpack("<e", raw[208:])[0]
    low = [(byte >> shift) & 15 for half in (ql[:64], ql[64:]) for shift in (0, 4) for byte in half]
    high = [(byte >> shift) & 3 for half in (qh[:32], qh[32:]) for shift in (0, 2, 4, 6) for byte in half]
    return [step*scales[i//16]*((a | b << 4)-32) for i, (a, b) in enumerate(zip(low, high))]


class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """A tiny file with the real layout and the real layer width, but random weights and few rows."""
        rng = random.Random(7)
        cls.weights = [rng.gauss(0, .02) for _ in range(WIDTH)]
        row = package.encode(cls.weights)
        fields = [text(b"general.alignment")+struct.pack("<II", 4, 64), text(b"name")+struct.pack("<I", 8)+text(b"stand-in"),
                  text(b"tokens")+struct.pack("<IIQ", 9, 8, 2)+text(b"a")+text(b"bc"), text(b"scores")+struct.pack("<IIQ", 9, 6, 3)+bytes(12), text(b"on")+struct.pack("<I?", 7, True)]
        tensors = [text(b"token_embd.weight")+struct.pack("<IQIQ", 1, 16, 0, 0), text(b"output.weight")+struct.pack("<IQQIQ", 2, WIDTH, ROWS, 14, 64)]
        head = b"GGUF"+struct.pack("<IQQ", 3, len(tensors), len(fields))+b"".join(fields+tensors)
        head += bytes(-len(head) % 64)
        cls.start = len(head)+64
        cls.file = head+bytes(range(64))+row*ROWS+b"tail"
        cls.adapter = dict(TRAINED, B=TRAINED["B"][:3], vocab=[2, 5, 11])

    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup); self.root = Path(folder.name)
        self.base = self.root/"base.gguf"; self.base.write_bytes(self.file); self.out = self.root/"out"

    def make(self, **changes):
        options = dict(sha=hashlib.sha256(self.file).hexdigest(), size=len(self.file), say=lambda _: None)
        with mock.patch.object(package, "load_adapter", return_value=changes.pop("adapter", self.adapter)): return package.package(self.base, self.out, **dict(options, **changes))

    def test_reads_blocks_like_the_format_says(self):
        raw = random.Random(1).randbytes(208)+struct.pack("<e", .001)
        self.assertEqual(package.decode(raw), reference(raw))

    def test_rounding_error_is_small(self):
        again = package.decode(package.encode(self.weights))
        self.assertLess(sum((a-b)**2 for a, b in zip(again, self.weights)), .02**2*sum(a*a for a in self.weights))
        self.assertEqual(package.decode(package.encode([0.0]*256)), [0.0]*256)

    def test_changes_only_the_trained_rows(self):
        path, rows, worst = self.make(); made = path.read_bytes()
        self.assertEqual((rows, len(made)), (3, len(self.file))); self.assertLess(worst, .02)
        changed = {(i-self.start)//ROW for i, (a, b) in enumerate(zip(made, self.file)) if a != b}
        self.assertEqual(changed, {2, 5, 11}); self.assertEqual(self.base.read_bytes(), self.file)
        old = package.decode(self.file[self.start:self.start+ROW]); new = package.decode(made[self.start+5*ROW:self.start+6*ROW])
        wanted = [w+sum(self.adapter["B"][1][r]*TRAINED["A"][r][i] for r in range(32)) for i, w in enumerate(old)]
        self.assertLess(max(abs(a-b) for a, b in zip(new, wanted)), .002)
        self.assertGreater(max(abs(a-b) for a, b in zip(old, wanted)), .002)
        self.assertEqual({p.name for p in self.out.iterdir()}, {package.NAME, "athena-adapter.npz", "README.md"})
        self.assertIn(hashlib.sha256(made).hexdigest(), (self.out/"README.md").read_text(encoding="utf8"))

    def test_a_wrong_base_or_adapter_leaves_nothing_behind(self):
        for changes in (dict(sha="0"*64), dict(size=5), dict(adapter=dict(self.adapter, vocab=[2, 5, ROWS]))):
            with self.subTest(changes=list(changes)), self.assertRaises(ValueError): self.make(**changes)
            self.assertEqual(list(self.out.iterdir()), [])

    def test_never_replaces_a_finished_file(self):
        self.make()
        with self.assertRaisesRegex(ValueError, "already exists"): self.make()

    def test_the_trained_adapter_has_the_recorded_size(self):
        self.assertEqual(sum(len(row) for name in "AB" for row in TRAINED[name]), 120000); self.assertEqual(len(TRAINED["vocab"]), 166)

    def test_an_untried_or_different_file_is_not_called_ready_to_share(self):
        for same, code in ((True, 0), (False, 1)):
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(package, "package", return_value=(self.out/package.NAME, 166, .01)), mock.patch.object(package, "compare", return_value=same), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): self.assertEqual(package.main([str(self.base), "--try"]), code)
            self.assertEqual("hf upload" in out.getvalue(), same); self.assertEqual("don't share" in err.getvalue(), not same)


if __name__ == "__main__": unittest.main()
