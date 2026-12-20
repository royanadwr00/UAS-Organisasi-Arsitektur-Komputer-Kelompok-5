"""run_experiments.py - Eksperimen kinerja: 7 desain x 5 workload. Menulis results.json dan mencetak tabel."""
import json
from cache_sim import Config, WORKLOADS, make_designs, cost_model

MAIN_FOUR = ("Baseline DM-mod", "2-way LRU", "XOR-index (DM)", "XOR-Rehash v2 (usulan)")


def _winners(scores):
    min_val = min(scores.values())
    return [k for k, v in scores.items() if v == min_val]


def main():
    cfg = Config()
    out = {"config": cfg.__dict__, "main": {}, "sens": {}, "cost": {}}

    designs = make_designs(cfg)
    for d in designs.values():
        out["cost"][d.name] = cost_model(d, cfg)

    print("=== Hit rate (%) / AMAT (siklus model) ===")
    for w, gen in WORKLOADS.items():
        out["main"][w] = {}
        n = 0
        for dn, d in make_designs(cfg).items():
            d.run(gen())
            n = d.accesses
            out["main"][w][dn] = dict(accesses=d.accesses, hits=d.hits, misses=d.misses,
                                      hit_rate=round(100 * d.hit_rate, 2), amat=round(d.amat, 3),
                                      second_hits=d.second_hits, second_probes=d.second_probes)
        print(f"\n{w} (n={n})")
        for dn, r in out["main"][w].items():
            print(f"  {dn:26s} hit={r['hit_rate']:6.2f}%  AMAT={r['amat']:6.3f}  2nd-hit={r['second_hits']:5d} 2nd-probe={r['second_probes']:5d}")

    # sensitivitas AMAT terhadap asumsi waktu
    print("\n=== Sensitivitas AMAT ===")
    for aht in (1.0, 1.2, 1.5):
        for mp in (10, 20, 50):
            c = Config(assoc_hit_time=aht, miss_penalty=mp)
            key = f"assoc_hit={aht},miss_pen={mp}"
            out["sens"][key] = {}
            for w, gen in WORKLOADS.items():
                out["sens"][key][w] = {}
                for dn, d in make_designs(c).items():
                    out["sens"][key][w][dn] = round(d.run(gen()).amat, 3)
            # terbaik di antara 4 desain utama (sesuai tabel utama laporan) dan seluruh 7 desain
            best_main4 = {w: _winners({k: out["sens"][key][w][k] for k in MAIN_FOUR}) for w in WORKLOADS}
            best_all = {w: _winners(out["sens"][key][w]) for w in WORKLOADS}
            print(key)
            print("  4 utama :", best_main4)
            print("  semua 7 :", best_all)

    print("\n=== Biaya relatif ===")
    for k, v in out["cost"].items():
        print(k, v)

    with open("results.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
