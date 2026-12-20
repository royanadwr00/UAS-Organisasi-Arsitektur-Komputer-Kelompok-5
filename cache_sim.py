"""
cache_sim.py - Simulator model cache memory (Project Akhir OAK).

Semua angka waktu adalah SIKLUS MODEL, bukan waktu fisik. Alamat 32 bit,
cache data-only, tanpa model penulisan (semua akses dianggap baca/alokasi).

Desain yang tersedia:
  DirectMapped(index="mod"|"xor")        baseline dan varian XOR-index
  SetAssociative(ways, policy="LRU"|"FIFO")
  ColumnAssociative(index="mod"|"xor", guard=True|False)
      guard=False -> XOR-Rehash v1, guard=True -> XOR-Rehash v2 (usulan akhir)
"""
from dataclasses import dataclass
import random

ADDR_BITS = 32


@dataclass(frozen=True)
class Config:
    size: int = 4096            # byte
    block: int = 32             # byte
    miss_penalty: float = 20.0  # siklus model
    hit_time: float = 1.0       # siklus, probe pertama
    second_probe: float = 1.0   # siklus tambahan untuk probe kedua
    assoc_hit_time: float = 1.2  # asumsi hit time set-associative (tag compare paralel)

    def __post_init__(self):
        if self.block <= 0 or (self.block & (self.block - 1)) != 0:
            raise ValueError("Ukuran blok harus pangkat dua positif")
        if self.size <= 0 or (self.size & (self.size - 1)) != 0:
            raise ValueError("Ukuran cache harus pangkat dua positif")
        if self.size <= self.block:
            raise ValueError("Ukuran cache harus lebih besar dari ukuran blok")

    @property
    def lines(self):
        return self.size // self.block

    @property
    def offset_bits(self):
        return self.block.bit_length() - 1

    @property
    def index_bits(self):
        return self.lines.bit_length() - 1


class Cache:
    name = "base"

    def __init__(self, cfg=Config()):
        self.cfg = cfg
        self.reset()

    def reset(self):
        self.accesses = 0
        self.hits = 0
        self.second_hits = 0   # hit pada lokasi kedua (rehash)
        self.second_probes = 0  # jumlah probe kedua yang dilakukan
        self.cycles = 0.0

    # --- metrik ---
    @property
    def misses(self):
        return self.accesses - self.hits

    @property
    def hit_rate(self):
        return self.hits / self.accesses if self.accesses else 0.0

    @property
    def amat(self):
        return self.cycles / self.accesses if self.accesses else 0.0

    def run(self, trace):
        for a in trace:
            self.access(a)
        return self

    def access(self, addr):  # pragma: no cover
        raise NotImplementedError


class DirectMapped(Cache):
    def __init__(self, cfg=Config(), index="mod"):
        self.index = index
        self.name = "DM-" + index
        super().__init__(cfg)

    def reset(self):
        super().reset()
        self.blk = [None] * self.cfg.lines

    def idx(self, b):
        n = self.cfg.index_bits
        m = (1 << n) - 1
        if self.index == "mod":
            return b & m
        return (b & m) ^ ((b >> n) & m)

    def access(self, addr):
        c = self.cfg
        b = addr >> c.offset_bits
        i = self.idx(b)
        self.accesses += 1
        self.cycles += c.hit_time
        if self.blk[i] == b:
            self.hits += 1
            return True
        self.cycles += c.miss_penalty
        self.blk[i] = b
        return False


class SetAssociative(Cache):
    def __init__(self, cfg=Config(), ways=2, policy="LRU"):
        self.ways = ways
        self.policy = policy
        self.name = f"{ways}way-{policy}"
        super().__init__(cfg)

    def reset(self):
        super().reset()
        self.nsets = self.cfg.lines // self.ways
        self.sets = [[] for _ in range(self.nsets)]  # urutan: paling lama ... paling baru

    def access(self, addr):
        c = self.cfg
        b = addr >> c.offset_bits
        s = self.sets[b % self.nsets]
        self.accesses += 1
        self.cycles += c.assoc_hit_time
        if b in s:
            self.hits += 1
            if self.policy == "LRU":
                s.remove(b)
                s.append(b)
            return True
        self.cycles += c.miss_penalty
        if len(s) >= self.ways:
            s.pop(0)  # LRU: paling lama tak dipakai; FIFO: paling lama masuk
        s.append(b)
        return False


class ColumnAssociative(Cache):
    """Direct-mapped + lokasi alternatif (MSB indeks dibalik) + rehash bit.

    Tag yang disimpan = b >> n. Rehash bit = 1 berarti blok di baris itu
    berasal dari indeks utama j = i XOR MSB. Larik `blk` hanya untuk
    verifikasi (tidak dihitung sebagai biaya perangkat keras).
    guard=True  : jika baris utama berisi blok tergusur (rehash=1), langsung
                  ganti tanpa probe kedua dan tanpa memindahkan blok (v2).
    guard=False : selalu probe kedua dan selalu pindahkan blok lama (v1).

    Catatan model: sesuai diagram alir laporan (Gambar 1), baris utama kosong
    (valid=False) saat cold start tetap melanjutkan ke probe kedua agar perilaku
    konsisten dengan baseline hasil eksperimen.
    """

    def __init__(self, cfg=Config(), index="xor", guard=True):
        self.index = index
        self.guard = guard
        if index == "mod":
            self.name = "ColAssoc-mod"
        else:
            self.name = "XOR-Rehash-v2" if guard else "XOR-Rehash-v1"
        super().__init__(cfg)

    def reset(self):
        super().reset()
        L = self.cfg.lines
        self.valid = [False] * L
        self.tag = [0] * L
        self.rh = [0] * L
        self.blk = [None] * L

    def idx(self, b):
        n = self.cfg.index_bits
        m = (1 << n) - 1
        if self.index == "mod":
            return b & m
        return (b & m) ^ ((b >> n) & m)

    def _put(self, loc, b, rh):
        n = self.cfg.index_bits
        self.valid[loc] = True
        self.tag[loc] = b >> n
        self.rh[loc] = rh
        self.blk[loc] = b

    def access(self, addr):
        c = self.cfg
        n = c.index_bits
        b = addr >> c.offset_bits
        i = self.idx(b)
        j = i ^ (1 << (n - 1))
        t = b >> n
        self.accesses += 1
        self.cycles += c.hit_time

        # probe 1
        if self.valid[i] and self.rh[i] == 0 and self.tag[i] == t:
            assert self.blk[i] == b, "tag cocok tetapi blok berbeda"
            self.hits += 1
            return True

        if self.guard and self.valid[i] and self.rh[i] == 1:
            # baris utama dipakai blok tergusur -> miss langsung, ganti
            self.cycles += c.miss_penalty
            self._put(i, b, 0)
            return False

        # probe 2 (termasuk saat valid[i] == False sesuai Gambar 1 laporan)
        self.second_probes += 1
        self.cycles += c.second_probe
        if self.valid[j] and self.rh[j] == 1 and self.tag[j] == t:
            assert self.blk[j] == b, "tag cocok tetapi blok berbeda"
            self.hits += 1
            self.second_hits += 1
            # tukar: blok yang dicari ke lokasi utama i; rehash bit isi lama dibalik
            old = (self.valid[i], self.tag[i], self.rh[i], self.blk[i])
            self._put(i, b, 0)
            if old[0]:
                self.valid[j], self.tag[j], self.rh[j], self.blk[j] = (
                    True, old[1], old[2] ^ 1, old[3])
            else:
                self.valid[j] = False
                self.blk[j] = None
                self.rh[j] = 0
            return True

        # miss ganda
        self.cycles += c.miss_penalty
        if self.valid[i]:
            # pindahkan blok lama i ke j (menggusur isi j); rehash bit dibalik
            self.valid[j], self.tag[j], self.rh[j], self.blk[j] = (
                True, self.tag[i], self.rh[i] ^ 1, self.blk[i])
        self._put(i, b, 0)
        return False


# ----------------------------------------------------------------- biaya relatif
def cost_model(design, cfg=Config()):
    """Komponen biaya perangkat keras relatif (bit/gerbang), bukan area fisik."""
    L = cfg.lines
    ob = cfg.offset_bits
    if isinstance(design, SetAssociative):
        sets = L // design.ways
        n = sets.bit_length() - 1
        tag = ADDR_BITS - ob - n
        tag_store = L * (tag + 1)  # tag + valid
        extra = sets  # akurat untuk 2-way (1 bit LRU atau pointer FIFO per set)
        return dict(tag_bits=tag, comparators=design.ways,
                    comparator_bits=design.ways * tag,
                    tag_store_bits=tag_store, extra_state_bits=extra, xor_gates=0)
    n = cfg.index_bits
    tag = ADDR_BITS - ob - n
    if isinstance(design, DirectMapped):
        return dict(tag_bits=tag, comparators=1, comparator_bits=tag,
                    tag_store_bits=L * (tag + 1), extra_state_bits=0,
                    xor_gates=n if design.index == "xor" else 0)
    return dict(tag_bits=tag, comparators=1, comparator_bits=tag,
                tag_store_bits=L * (tag + 1), extra_state_bits=L,  # rehash bit per baris
                xor_gates=n if design.index == "xor" else 0)


# ----------------------------------------------------------------- workload
def wl_sequential(base=0x10000, nbytes=16384, passes=4, word=4):
    for _ in range(passes):
        for a in range(base, base + nbytes, word):
            yield a


def wl_random(base=0x20000, ws_bytes=6144, n=20000, word=4, seed=42):
    rng = random.Random(seed)
    for _ in range(n):
        yield base + rng.randrange(ws_bytes // word) * word


def wl_matrix_column(base=0x30000, rows=32, cols=32, row_stride=1024, passes=10, word=4):
    for _ in range(passes):
        for c in range(cols):
            for r in range(rows):
                yield base + r * row_stride + c * word


def wl_vector_add(base=0x40000, n=1024, gap=4096, passes=4, word=4):
    A, B, C = base, base + gap, base + 2 * gap
    for _ in range(passes):
        for i in range(n):
            yield A + i * word
            yield B + i * word
            yield C + i * word


def wl_far_arrays(base=0x100000, n=1024, gap=512 * 1024, passes=4, word=4):
    """Uji tekan (stress test) yang sengaja dirancang melawan XOR-index:
    dua array berjarak 128 x ukuran cache (2^19 byte) sehingga (tag & mask)
    sama dan XOR tidak memisahkan indeks keduanya."""
    A, B = base, base + gap
    for _ in range(passes):
        for i in range(n):
            yield A + i * word
            yield B + i * word


WORKLOADS = {
    "W1 Sekuensial": wl_sequential,
    "W2 Acak": wl_random,
    "W3 Matriks kolom": wl_matrix_column,
    "W4 Penjumlahan vektor": wl_vector_add,
    "W5 Dua array jauh (uji tekan XOR)": wl_far_arrays,
}


def make_designs(cfg=Config()):
    return {
        "Baseline DM-mod": DirectMapped(cfg, "mod"),
        "2-way LRU": SetAssociative(cfg, 2, "LRU"),
        "2-way FIFO": SetAssociative(cfg, 2, "FIFO"),
        "XOR-index (DM)": DirectMapped(cfg, "xor"),
        "Column-assoc (mod)": ColumnAssociative(cfg, "mod", True),
        "XOR-Rehash v1": ColumnAssociative(cfg, "xor", False),
        "XOR-Rehash v2 (usulan)": ColumnAssociative(cfg, "xor", True),
    }
