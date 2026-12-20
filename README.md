# Simulator Cache XOR-Rehash (Project Akhir OAK, Informatika UNIB)

Simulator model cache memory dalam Python (tanpa dependensi luar, Python 3.8+).
Semua waktu dalam SIKLUS MODEL, bukan waktu fisik. 

## Isi
| Berkas | Fungsi |
| --- | --- |
| cache_sim.py | Model cache: DirectMapped, SetAssociative, ColumnAssociative; model biaya; 5 generator workload |
| tests.py | 10 uji fungsional dan validasi (kasus batas, siklus model eksak, validasi silang DM-mod/2-way/DM-xor, invarian valid/tag/rehash/lokasi) |
| run_experiments.py | Menjalankan 7 desain x 5 workload, uji sensitivitas (4 desain utama & semua 7 desain), menulis results.json |
| results.json | Hasil mentah eksperimen (dibangkitkan ulang oleh run_experiments.py) |

## Cara menjalankan
```bash
python -m unittest -v tests      # 10 uji, harus lulus semua (gunakan python3 di Linux/macOS/WSL)
python run_experiments.py        # mencetak tabel dan menulis results.json
```
Hasil deterministik (seed tetap, cache kosong di awal).

## Konfigurasi dasar
Cache data 4 KB, blok 32 byte, 128 baris, alamat 32 bit. Hit time 1 siklus, probe kedua +1 siklus,
penalti miss 20 siklus, hit time 2-way 1,2 siklus (asumsi). Ubah lewat kelas `Config` di `cache_sim.py`.

## Desain
- `Baseline DM-mod`: direct-mapped, indeks modulo.
- `2-way LRU / FIFO`: set-associative, kapasitas sama.
- `XOR-index (DM)`: indeks = bit rendah blok XOR bit rendah tag.
- `Column-assoc (mod)`: direct-mapped + lokasi alternatif (MSB indeks dibalik) + rehash bit.
- `XOR-Rehash v1`: XOR-index + lokasi alternatif, tanpa guard (versi awal).
- `XOR-Rehash v2 (usulan)`: v1 + guard: baris utama berisi blok titipan (rehash = 1) langsung ditimpa.

## Workload
- `W1 Sekuensial`: menyapu array 16 KB sebanyak 4 putaran, kata 4 byte (16.384 akses).
- `W2 Acak`: alamat acak seragam area kerja 6 KB, seed=42 (20.000 akses).
- `W3 Matriks kolom`: matriks 32 x 32 per kolom, jarak baris 1.024 byte, 10 putaran (10.240 akses).
- `W4 Penjumlahan vektor`: 3 array berjarak 4 KB (1.024 elemen/array), 4 putaran (12.288 akses).
- `W5 Dua array jauh`: 2 array berjarak 512 KB (2^19 byte, 1.024 elemen/array), 4 putaran (8.192 akses) — uji tekan terhadap XOR-index.

W3 sampai W5 sengaja berorientasi konflik.

## Catatan model & batas simulasi
- Tanpa penulisan, cache bertingkat, prefetching, multi-thread, dan waktu fisik.
- Sesuai diagram alir Gambar 1 laporan, baris utama kosong (`valid = False`) saat cold start tetap melalui probe kedua.
- Pada uji sensitivitas W1, `XOR-Rehash v1` memiliki AMAT terendah di antara seluruh 7 desain, sedangkan di antara 4 desain utama (`Baseline DM-mod`, `2-way LRU`, `XOR-index (DM)`, `XOR-Rehash v2`), pemenang per workload tidak berubah pada seluruh 9 kombinasi parameter.
- `cost_model` menghitung biaya relatif komponen (bit/gerbang), akurat untuk 2-way (1 bit LRU/pointer FIFO per set).

## Dependensi & Lisensi
- **Pustaka pihak ketiga:** Tidak ada (hanya pustaka standar Python: `dataclasses`, `random`, `unittest`, `collections`, `json`).
- **Lisensi:** MIT License / Lisensi Akademik Internal Kelompok (Project Akhir Organisasi dan Arsitektur Komputer, Informatika, Universitas Bengkulu).

## Rujukan
Kavi, Nwachukwu, Fawibe (2012); Gupta dan Singh (2017); Farnazo (2026). Lihat laporan.
Draf awal kode dibuat dengan bantuan Claude (Anthropic), kemudian diperiksa, dilengkapi pengujiannya, dan diverifikasi dengan `tests.py`.
