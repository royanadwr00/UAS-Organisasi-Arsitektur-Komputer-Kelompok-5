"""tests.py - Uji fungsional dan validasi model. Jalankan: python -m unittest -v tests"""
import random
import unittest
from collections import OrderedDict

from cache_sim import (Config, DirectMapped, SetAssociative, ColumnAssociative,
                       WORKLOADS, make_designs)

CFG = Config()
SIZE = CFG.size  # 4096 -> dua alamat berjarak SIZE memiliki indeks modulo yang sama


class RefSetAssoc:
    """Model acuan independen (OrderedDict) untuk validasi silang DM-mod & 2-way LRU."""

    def __init__(self, cfg, ways):
        self.nsets = cfg.lines // ways
        self.ways = ways
        self.ob = cfg.offset_bits
        self.sets = [OrderedDict() for _ in range(self.nsets)]
        self.hits = 0

    def access(self, addr):
        b = addr >> self.ob
        s = self.sets[b % self.nsets]
        if b in s:
            s.move_to_end(b)
            self.hits += 1
        else:
            if len(s) >= self.ways:
                s.popitem(last=False)
            s[b] = True


class RefDirectMappedXor:
    """Model acuan independen (dict) untuk validasi silang DirectMapped XOR."""

    def __init__(self, cfg):
        self.ob = cfg.offset_bits
        self.n = cfg.index_bits
        self.mask = (1 << self.n) - 1
        self.table = {}
        self.hits = 0

    def access(self, addr):
        b = addr >> self.ob
        idx = (b & self.mask) ^ ((b >> self.n) & self.mask)
        if self.table.get(idx) == b:
            self.hits += 1
        else:
            self.table[idx] = b


class FunctionalTests(unittest.TestCase):
    # T1
    def test_01_cold_miss_lalu_hit(self):
        for d in make_designs(CFG).values():
            self.assertFalse(d.access(0x1000), d.name)
            self.assertTrue(d.access(0x1000), d.name)

    # T2
    def test_02_blok_sama_offset_berbeda_hit(self):
        for d in make_designs(CFG).values():
            d.access(0x2000)
            self.assertTrue(d.access(0x2000 + 31), d.name)   # byte terakhir blok
            self.assertFalse(d.access(0x2000 + 32), d.name)  # blok berikutnya

    # T3
    def test_03_konflik_baseline_pingpong_usulan_tidak(self):
        a, b = 0x10000, 0x10000 + SIZE
        dm = DirectMapped(CFG, "mod")
        prop = ColumnAssociative(CFG, "xor", True)
        for _ in range(5):
            dm.access(a); dm.access(b)
            prop.access(a); prop.access(b)
        self.assertEqual(dm.hits, 0)       # ping-pong terus
        self.assertEqual(prop.hits, 8)     # hanya 2 miss awal

    # T4 (kasus batas)
    def test_04_alamat_batas(self):
        for d in make_designs(CFG).values():
            self.assertFalse(d.access(0x0), d.name)
            self.assertTrue(d.access(0x0), d.name)
            self.assertFalse(d.access(0xFFFFFFFF), d.name)
            self.assertTrue(d.access(0xFFFFFFE0), d.name)  # blok yang sama

    # T5 (swap pada hit lokasi kedua + verifikasi siklus model eksak)
    def test_05_swap_hit_lokasi_kedua(self):
        c = ColumnAssociative(CFG, "mod", True)
        a, b = 0x0, SIZE          # indeks utama sama (0)
        c.access(a)
        self.assertAlmostEqual(c.cycles, 22.0)  # miss ganda + probe 2 (1+1+20)
        c.access(b)
        self.assertAlmostEqual(c.cycles, 44.0)  # +22 siklus; b di i=0, a pindah ke alt
        self.assertEqual(c.rh[0], 0)
        self.assertEqual(c.rh[1 << (CFG.index_bits - 1)], 1)

        cy_before = c.cycles
        self.assertTrue(c.access(a))            # hit di lokasi kedua
        self.assertEqual(c.second_hits, 1)
        self.assertAlmostEqual(c.cycles - cy_before, 2.0)  # probe 1 + probe 2
        self.assertEqual(c.rh[0], 0)            # a kini di i=0
        self.assertEqual(c.rh[1 << (CFG.index_bits - 1)], 1)  # b dipindah ke alt

        before = c.second_probes
        cy_before = c.cycles
        self.assertTrue(c.access(a))            # kini di lokasi utama
        self.assertEqual(c.second_probes, before)  # tanpa probe kedua
        self.assertAlmostEqual(c.cycles - cy_before, 1.0)  # hanya probe 1

    # T6 (guard rehash bit + verifikasi siklus miss guard eksak)
    def test_06_guard_rehash_tidak_memindahkan(self):
        c = ColumnAssociative(CFG, "mod", True)
        n = CFG.index_bits
        i = 5
        j = i ^ (1 << (n - 1))
        blk = lambda idx, tag: (tag << n) | idx
        sh = CFG.offset_bits
        c.access(blk(j, 0) << sh)      # X, indeks utama j
        c.access(blk(j, 1) << sh)      # Y, indeks utama j: X dipindah ke i (rehash=1)
        self.assertEqual(c.rh[i], 1)

        cy_before = c.cycles
        self.assertFalse(c.access(blk(i, 2) << sh))  # Z, indeks utama i: guard -> ganti langsung
        self.assertEqual(c.rh[i], 0)
        self.assertEqual(c.blk[j], blk(j, 1))   # Y tetap di lokasi utamanya
        self.assertEqual(c.second_probes, 2)    # Z tidak melakukan probe kedua
        self.assertAlmostEqual(c.cycles - cy_before, 21.0)  # 1 + 20 tanpa probe 2

    # T7 (LRU vs FIFO, selaras Gupta & Singh, Farnazo)
    def test_07_lru_vs_fifo(self):
        nsets = CFG.lines // 2
        A, B, C = 0, nsets * 32, 2 * nsets * 32   # satu set yang sama
        seq = [A, B, A, C, A]   # LRU menyimpan A; FIFO membuang A saat C masuk
        lru, fifo = SetAssociative(CFG, 2, "LRU"), SetAssociative(CFG, 2, "FIFO")
        lru.run(seq); fifo.run(seq)
        self.assertEqual((lru.hits, fifo.hits), (2, 1))

    # T8 (validasi silang dengan model acuan: DM-mod, 2-way LRU, dan DM-xor)
    def test_08_validasi_silang_acuan(self):
        rng = random.Random(7)
        trace = [rng.randrange(0, 1 << 20) & ~3 for _ in range(30000)]
        trace += [rng.randrange(0, 2 * SIZE) & ~3 for _ in range(30000)]
        for ways in (1, 2):
            ref = RefSetAssoc(CFG, ways)
            for a in trace:
                ref.access(a)
            mine = (DirectMapped(CFG, "mod") if ways == 1
                    else SetAssociative(CFG, 2, "LRU")).run(trace)
            self.assertEqual(mine.hits, ref.hits, f"{ways}-way tidak cocok")
            self.assertEqual(mine.misses, mine.accesses - mine.hits)

        ref_xor = RefDirectMappedXor(CFG)
        for a in trace:
            ref_xor.access(a)
        mine_xor = DirectMapped(CFG, "xor").run(trace)
        self.assertEqual(mine_xor.hits, ref_xor.hits, "DM-xor tidak cocok")
        self.assertAlmostEqual(
            mine_xor.cycles,
            mine_xor.hits * CFG.hit_time + mine_xor.misses * (CFG.hit_time + CFG.miss_penalty),
        )

    # T9 (invarian: tanpa duplikat, konsistensi valid/tag/rehash/posisi baris)
    def test_09_invarian_tanpa_duplikat(self):
        def check_invariants(c):
            blks = [x for x in c.blk if x is not None]
            self.assertEqual(len(blks), len(set(blks)), f"{c.name}: ditemukan blok ganda")
            for loc, b in enumerate(c.blk):
                self.assertEqual(c.valid[loc], b is not None, f"{c.name}: valid tak sesuai di {loc}")
                self.assertIn(c.rh[loc], (0, 1), f"{c.name}: rehash bit tidak valid di {loc}")
                if b is not None:
                    home = c.idx(b)
                    alt = home ^ (1 << (CFG.index_bits - 1))
                    self.assertEqual(c.tag[loc], b >> CFG.index_bits,
                                     f"{c.name}: tag tak sesuai di {loc}")
                    if c.rh[loc] == 0:
                        self.assertEqual(loc, home, f"{c.name}: rh=0 tetapi bukan di home")
                    else:
                        self.assertEqual(loc, alt, f"{c.name}: rh=1 tetapi bukan di alt")

        rng = random.Random(11)
        for guard in (True, False):
            for index in ("mod", "xor"):
                c = ColumnAssociative(CFG, index, guard)
                for _ in range(60000):
                    c.access(rng.randrange(0, 4 * SIZE) & ~3)
                    if c.accesses % 5000 == 0:
                        check_invariants(c)
                check_invariants(c)
                # periksa konsistensi hitungan siklus total model
                expected_cycles = (
                    c.accesses * CFG.hit_time
                    + c.second_probes * CFG.second_probe
                    + c.misses * CFG.miss_penalty
                )
                self.assertAlmostEqual(c.cycles, expected_cycles, msg=c.name)

    # T10 (determinisme: kondisi awal terkontrol)
    def test_10_deterministik(self):
        for name, wl in WORKLOADS.items():
            r1 = [d.run(wl()).hits for d in make_designs(CFG).values()]
            r2 = [d.run(wl()).hits for d in make_designs(CFG).values()]
            self.assertEqual(r1, r2, name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
