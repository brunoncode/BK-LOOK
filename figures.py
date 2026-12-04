import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import LogLocator, NullFormatter

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Times New Roman", "Liberation Serif", "TeX Gyre Termes", "DejaVu Serif"],
    "font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8,
    "xtick.labelsize": 7.5, "ytick.labelsize": 7.5, "legend.fontsize": 7,
    "axes.edgecolor": "#666666", "axes.linewidth": 0.6,
    "xtick.color": "#444444", "ytick.color": "#444444",
    "axes.grid": True, "grid.color": "#e3e3e3", "grid.linewidth": 0.5,
    "savefig.dpi": 300,
})

# Reference categorical palette, fixed order; colour follows the entity.
STYLE = {
    "BK-LOOK+": dict(color="#257de0", marker="o", ls="-", lw=1.8, ms=4),
    "BK-LOOK":  dict(color="#f47230", marker="s", ls="--", lw=1.4, ms=3.5),
    "FCFS":     dict(color="#00b894", marker="^", ls="-", lw=1.0, ms=3.5),
    "SSTF":     dict(color="#f2a600", marker="v", ls="-", lw=1.0, ms=3.5),
    "SCAN":     dict(color="#ee7fac", marker="D", ls=":", lw=1.1, ms=3),
    "C-SCAN":   dict(color="#008a17", marker="x", ls=":", lw=1.1, ms=3.5),
    "LOOK":     dict(color="#6a4ce2", marker="P", ls="-.", lw=1.0, ms=3.5),
    "C-LOOK":   dict(color="#ec4647", marker="*", ls="-.", lw=1.0, ms=4),
}
ORDER = ["BK-LOOK+", "BK-LOOK", "FCFS", "SSTF", "SCAN", "C-SCAN", "LOOK", "C-LOOK"]

d = json.load(open("results.json"))
rates = [20, 40, 60, 80, 100, 120, 140, 160, 180, 200]

# ---------------- Fig. 2: mean response time vs offered load ----------------
fig, ax = plt.subplots(figsize=(3.45, 2.85))
for a in ORDER:
    ys = [d["sweep"][a][str(r)]["all"]["mean"] for r in rates]
    ax.plot(rates, ys, label=a, **{k: v for k, v in STYLE[a].items() if k in ("color", "marker", "ls", "lw")},
            markersize=STYLE[a]["ms"])
ax.set_yscale("log")
ax.set_xlabel("Offered load (requests per second)")
ax.set_ylabel("Mean response time (ms, log scale)")
ax.set_xlim(15, 205)
ax.legend(ncol=4, frameon=False, loc="lower center", bbox_to_anchor=(0.45, 1.0), handlelength=2.2, columnspacing=0.8, fontsize=6.6, borderaxespad=0.2)
ax.yaxis.set_minor_formatter(NullFormatter())
fig.tight_layout(pad=0.3)
fig.savefig("fig_mean_response.png")
plt.close(fig)

# ---------------- Fig. 3: throughput vs offered load ----------------
fig, ax = plt.subplots(figsize=(3.45, 2.35))
ax.plot([20, 200], [20, 200], color="#9c9c9c", lw=0.8, ls="-", label="Offered load")
for a in ["BK-LOOK+", "BK-LOOK", "FCFS", "LOOK", "C-LOOK"]:
    ys = [d["sweep"][a][str(r)]["all"]["tput"] for r in rates]
    ax.plot(rates, ys, label=a, **{k: v for k, v in STYLE[a].items() if k in ("color", "marker", "ls", "lw")},
            markersize=STYLE[a]["ms"])
ax.set_xlabel("Offered load (requests per second)")
ax.set_ylabel("Throughput (requests per second)")
ax.set_xlim(15, 205)
ax.set_ylim(0, 210)
ax.legend(frameon=False, loc="upper left", handlelength=2.4)
fig.tight_layout(pad=0.3)
fig.savefig("fig_throughput.png")
plt.close(fig)

# ---------------- Fig. 1: head trajectories for the textbook queue ----------------
st = d["static"]
h0 = 53
panels = ["FCFS", "SSTF", "SCAN", "C-SCAN", "LOOK", "C-LOOK"]
fig, axes = plt.subplots(3, 2, figsize=(3.45, 3.9), sharex=True)
for ax, a in zip(axes.flat, panels):
    tot = st[a][0]
    order = st[a][1]
    path = [h0]
    ret = None
    if a == "SCAN":
        path = [h0] + [c for c in order if c < h0] + [0] + [c for c in order if c >= h0]
    elif a == "C-SCAN":
        up = [c for c in order if c >= h0]
        lo = [c for c in order if c < h0]
        path = [h0] + up + [199]
        ret = (199, 0)
        path2 = [0] + lo
    elif a == "C-LOOK":
        up = [c for c in order if c >= h0]
        lo = [c for c in order if c < h0]
        path = [h0] + up
        ret = (up[-1], lo[0])
        path2 = lo
    else:
        path = [h0] + order
    col = "#257de0"
    ys = list(range(len(path)))
    ax.plot(path, ys, color=col, lw=1.1, marker="o", ms=2.6)
    if ret is not None:
        y0 = ys[-1]
        ax.plot([ret[0], ret[1]], [y0, y0 + 1], color="#9c9c9c", lw=1.0, ls="--")
        ys2 = list(range(y0 + 1, y0 + 1 + len(path2)))
        ax.plot(path2, ys2, color=col, lw=1.1, marker="o", ms=2.6)
    ax.invert_yaxis()
    ax.set_xlim(-5, 204)
    ax.set_yticks([])
    if a in ("C-SCAN", "C-LOOK"):
        ax.set_title(f"{a}: {st[a][2]} (+{tot - st[a][2]} return)", pad=2)
    else:
        ax.set_title(f"{a}: {tot} cylinders", pad=2)
    ax.grid(axis="y", visible=False)
for ax in axes[-1]:
    ax.set_xlabel("Cylinder")
    ax.set_xticks([0, 53, 100, 150, 199])
fig.tight_layout(pad=0.3, h_pad=0.6, w_pad=0.6)
fig.savefig("fig_trajectories.png")
plt.close(fig)
print("figures written")
