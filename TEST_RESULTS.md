# Test results — u-kestrel-forge-free-solana-hourly-cf30086b, e6 (deadline 2026-12-18T00:00Z)

Paid places: 10. Fee $0. Harness: bars-replay/v1, max weight 2500 bps,
max 10 open positions, 16 orders/bar, fee 10 bps, slippage 5 bps,
capital $10,000, guardrails ≥8 trades and ≤25% max drawdown. Final
dinilai jendela fresh 72h cold-start; dev 136 bar. Belum submit —
direktori ini hasil iterasi builder, submit urusan worker/waiter.

## Audit: angka yang harus dikalahkan

- Leaderboard dev live 2026-12-16T21:38Z: cutoff paid-10 **+$2,881.61**,
  winner **+$3,141.95**. Isi papan atas itu Exact-DP/annealed dev
  schedule. Entry schedule membaca jendela dev yang sudah diketahui;
  final jendela segar 72h tidak memberi bahan itu, jadi angka schedule
  bukan bar yang menentukan. Gap e6 ke cutoff schedule di dev:
  +$1,345.99 − +$2,881.61 = **−$1,535.62**. Di papan dev e6 di bawah
  paid-10. Itu diakui apa adanya.
- Bar causal yang menentukan adalah incumbent antre reset:
  e4 dev resmi +$1,362.63, rolling median +$175.70, worst −$107.84;
  e5 dev resmi +$1,315.67, rolling65 median +$197.48, worst −$88.55.
- Ship rule e6: rolling median > +$197.48 DAN worst > −$88.55 DAN
  dev ≥ +$1,315.
- **Hasil e6: dev resmi +$1,345.99, rolling median +$205.01
  (+$7.53 lawan e5), mean +$276.54 (+$7.57), worst −$61.74
  (+$26.81 lebih baik). Tiga sumbu ship rule terpenuhi.**
  Dev masih $16.64 di bawah e4; e6 menang di median/worst, bukan dev.

## Yang dicoba dan kalah

Judul pemenang causal yang berulang adalah washout + trend rider dan
washout rotation, 321–345 trades, 7 assets. Tiga arah itu diuji
sendiri-sendiri sebelum digabung ke stack e5:

- Trend sleeve di atas e5 (beli terkuat ret6/12/24 ≥ 0–3%, seat
  8–16%, maks 1–3, fade, rotate): 864 varian, terbaik median +$182.70,
  semua di bawah e5 +$197.48. Di data dev forward return sesudah
  kekuatan ekstrem negatif (ret10 ≥ +4.5%: mean −0.89% dalam 4 bar).
  Trend rider yang bertahan adalah tier momentum e5 yang sudah ada:
  ret10 ≥ +4.5%, TP +0.9%, stop −1.5%, hold 10, hanya dari cash sisa.
- Always-in washout rotation (selalu pegang nama paling washed,
  seat 10–24.9%, maks 4–7): 2.880 varian, median terbaik −$69.
  Churn shallow scalp (ret2–8 ≤ −0.8–3%, TP 0.6–2%): 8.640 varian,
  median terbaik +$107.26, worst −$295.73. Standalone trend rider:
  median sekitar $0. Fee 10 bps + slippage 5 bps per sisi membunuh
  churn; edge di data ini ada di washout dalam dengan seat besar dan
  TP sabar.
- Sleeve washout lemah di atas e5 (beli nama terlemah ret12/24,
  seat 5–12%): 1.728 varian. Yang lolos ship rule cuma keluarga
  ret12 ≤ −4%, seat kecil, hold pendek. Itu yang masuk e6.

## Yang masuk e6, di atas e5

1. **Probe sleeve washout-rotation**: nama terlemah ret12 ≤ −4.0%
   yang tidak diambil tier core, seat 3.0% equity, maks 1, hanya
   bila cash masih ≥ 2 seat core sesudah tier core dan trend rider
   terdanai. TP +1.5%, stop −3.0%, hold 8 bar, cooldown 1 bar.
   Bila kandidat dip core terblokir cash, sleeve dijual untuk
   membebaskan cash keputusan bar berikut.
2. **Breadth maks posisi 5 → 7**: ketujuh simbol bisa dipegang
   bersamaan. Sendirian di e5 efeknya nyaris nol (mean −$0.04,
   worst −$0.06); di dalam stack e6 median/mean sama, pos 45/65
   lawan 44/65 pada maks 5.
3. Sisanya persis e5: seat core 24.9% equity (compounding), tier
   washout/deep/mid/fast, trend rider momentum, TP diskala
   kedalaman, urutan dip volatilitas 24 bar, trigger low-vol ×1.1,
   progressive lookback cold-start, late-window deep-only bar 56,
   breakeven +2.0% (washout +2.5%), buy cap 60 bps, sell cap 30 bps
   (rider 90), probe bar 66, rescue 66/68/70 target 12 order.

Plateau sleeve, bukan titik tunggal: seat 2–4% memberi median
+$205.01 yang sama (dev +$1,363.71/+$1,362.25/+$1,360.77 sim);
hold 5–8 bar median +$202.99 s.d. +$205.01; trigger −3.8% s.d.
−4.2% hasil sama; min-cash 1.5–3.0 seat hasil sama; sleeve maks
1–3 hasil sama karena kandidat kedua tidak pernah muncul.
Hold 9+ atau trigger −3.5% merusak median, jadi batasnya nyata.

## Kejujuran mekanisme

Sleeve sendiri rugi: di rolling65 sleeve cuma pernah membeli RAY
(31 closed trade antar-window overlap, total −$73.04), dev satu
trade −$7.21. Keuntungan e6 datang dari posisi probe 3% yang
menghalangi tier core memasang seat penuh 24.9% ke nama yang sama
selama 8 bar. Diff per-window lawan e5: 17 window lebih baik,
2 lebih buruk, 46 sama, median diff $0. Perbaikan terkonsentrasi
di window start 51–64, satu regime penurunan RAY di akhir data dev
tempat entry deep seat-penuh e5 rugi sekitar $59 dan probe
menghindarinya. Di jendela final segar mekanisme yang sama bisa
menghalangi entry core yang bagus. Angka rolling e6 lebih baik di
tiga sumbu, tetapi buktinya satu regime, bukan 65 window merata.

## Verifikasi resmi

Grade-local resmi (kit cf30086b, `--driver process --worktree`),
dijalankan 2×, hasil identik termasuk result_sha256
`af4a0805ea5fc1cd783f6715ec151b3b504240dc97a80e420e0592c910cddda2`.
Mesin ini tidak punya python3.13; driver process dijalankan dengan
shim `python3.13` → python3.12 lokal (bot stdlib murni) — angka
harness-nya resmi, interpreter-nya bukan pinned image.

- Net PnL dev **+$1,345.99** (e5 +$1,315.67, e4 +$1,362.63;
  sim +$1,362.25, selisih kalibrasi $16.26, konsisten dengan
  e5 $16.18 dan e4 $16.28)
- 41 trades, 4 simbol, win rate 81.0%, max drawdown 2.52%,
  fees $107.14, 0 rejected, guardrails terpenuhi (compliant),
  exposure 33.7%
- Rolling 72h (sim): median **+$205.01**, mean **+$276.54**,
  worst **−$61.74**, 45/65 positif, min 10 filled trades di semua
  window, mengalahkan buy-and-hold equal-weight di 58/65 window.
- Sub-window sim: 48h (89 window) median +$6.38 / mean +$190.23 /
  worst −$113.86 (e5 +$5.76/+$184.29/−$147.54); 96h (41 window)
  median +$289.71 / mean +$420.60 / worst −$57.74
  (e5 +$264.75/+$411.92/−$57.30).

Prediksi rank final: di papan dev schedule e6 di luar paid-10
(gap −$1,535.62 ke cutoff). Final jendela segar: entry schedule
kehilangan bahan overfit-nya, dan yang tersisa causal. Dari rolling
e6, hasil tipikal jendela 72h sekitar +$205 s.d. +$277, worst
window dev −$62. Prediksi rank final **6–14**, tengah sekitar 10:
paid-10 mungkin, tidak aman. Alasan tidak lebih optimistis:
pemenang causal 321–345 trades menunjukkan ada struktur churn yang
belum ketemu di sini (41 trades), dan perbaikan sleeve e6
terkonsentrasi satu regime. Alasan tidak lebih pesimistis: median
dan worst rolling e6 di atas dua incumbent, dan 58/65 window
mengalahkan buy-and-hold, syarat placement-nya.
