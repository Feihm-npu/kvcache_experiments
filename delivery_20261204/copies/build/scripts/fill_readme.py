#!/usr/bin/env python3
"""C1 (req_1126): fill the data-driven parts of copies/build/README.md.

  python3 fill_readme.py --build <copies/build>

Reads offsets/selection.json, copies.json, tables/comparison.json, offsets/delay_deviation.json and
the delay and node tables of the original and of the copies, fills the {PLACEHOLDERS} of
scripts/README.template.md and writes README.md. Run again after any of those change; every number
in README.md comes from here.
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

P = "system_i/puf_flam_top/inst/"
CHECKS = ("setup", "hold", "recovery", "removal")


def short(name):
    return name.replace(P, "")


def fd(v):
    """A signed integer the way the text writes it (with the minus sign U+2212)."""
    return ("%+d" % v).replace("-", "\u2212")


def f2(v):
    return ("%+.3f" % v).replace("-", "\u2212")


def fmt_ps(v):
    return fd(round(v))


def rows(path):
    return [l.split("\t") for l in Path(path).read_text().splitlines()]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", type=Path, required=True)
    args = ap.parse_args()
    b = args.build
    sel = json.loads((b / "offsets/selection.json").read_text())
    reg = json.loads((b / "copies.json").read_text())
    comp = json.loads((b / "tables/comparison.json").read_text())
    dev = json.loads((b / "offsets/delay_deviation.json").read_text())
    by_dy = dict((c["offset"]["dY"], c) for c in dev["candidates"].values())
    names = [c["name"] for c in sel["copies"]]
    dY = dict((c["name"], c["dY"]) for c in sel["copies"])
    three = "、".join("%s (0,%s)" % (n, fd(dY[n])) for n in names)

    # ---- the original: every driver -> load delay, and for every moved net its columns and rows
    orig = dict((tuple(r[:3]), r) for r in rows(b / "tables/orig/orig_net_delays.tsv"))
    cols, tys = collections.defaultdict(set), collections.defaultdict(set)
    for r in rows(b / "tables/orig/orig_nodes.tsv"):
        m = re.match(r".*_X(\d+)Y(\d+)/", r[1])
        cols[r[0]].add(int(m.group(1)))
        tys[r[0]].add(int(m.group(2)))

    def group_of(net):
        if net == P + "oi_launch_r_reg_n_0":
            return "launch"
        if cols[net] & {8, 9} and any(x >= 10 for x in cols[net]):
            return "cross"
        return "near"

    # ---- per copy: shifts, differing cell arcs, differing timing checks
    shifts, arcs, checks = {}, {}, {}
    oa = rows(b / "tables/orig/orig_cell_delays.tsv")
    for n in names:
        cp = dict((tuple(r[:3]), r) for r in rows(b / ("tables/%s/%s_net_delays.tsv" % (n, n))))
        shifts[n] = dict((k, float(cp[k][5]) - float(orig[k][5])) for k in orig
                         if orig[k][3] != "NONE" and cp[k][3] != "NONE" and cp[k][5] != orig[k][5])
        ca = rows(b / ("tables/%s/%s_cell_delays.tsv" % (n, n)))
        arcs[n] = [(o, c) for o, c in zip(oa, ca) if o != c and o[3] not in CHECKS]
        checks[n] = [(o, c) for o, c in zip(oa, ca) if o != c and o[3] in CHECKS]
    all_shifts = [v for n in names for v in shifts[n].values()]
    race_of = dict((n, [l["race_difference_change_ps"] for l in by_dy[dY[n]]["lanes"]]) for n in names)
    stage_of = dict((n, [l["largest_stage_change_ps"] for l in by_dy[dY[n]]["lanes"]]) for n in names)
    assert len(set(len(checks[n]) for n in names)) == 1

    # ---- bullet 5 of the summary
    bullet = (
        "**延迟表并不逐行相同**，这是本部分最主要的偏差：\n"
        "   - 单元的输入脚到输出脚的单元延迟（1,566 行）：%s。\n"
        "   - %d 条时序检查弧（寄存器输入脚之间的 setup/hold 等，不属于需求要的\"输入脚到输出脚\"）里，每个副本都有 %d 条不同：launch 寄存器的 recovery 和 removal，因为它的复位网在搬移范围之外、被重新布线。\n"
        "   - 布线延迟（1,049 行）：%s，变化在 %s 到 %s ns 之间。原因是 Vivado 的器件时序模型里，同一类连线在不同位置上的延迟并不相同，哪一些网会变取决于副本落在哪一带（第 7 节有隔离实验）。\n"
        "   - 对仲裁器的影响：每条 lane 的\"上路减下路\"到达时间差，在 %s。同一型号的另一块芯片上这个差值本来就会变，副本能不能当作\"另一块芯片\"，要看你们的判断；数都列在第 7.2 节。\n"
    ) % ("、".join("%s %s" % (n, "与原设计逐行相同" if not arcs[n] else "有 %d 行不同" % len(arcs[n])) for n in names),
         len([r for r in oa if r[3] in CHECKS]), len(checks[names[0]]),
         "、".join("%s 有 %d 行" % (n, len(shifts[n])) for n in names), f2(min(all_shifts)), f2(max(all_shifts)),
         "、".join("%s 里变化 %s ps（lane 0 到 3）" % (n, "/".join(fmt_ps(v) for v in race_of[n])) for n in names))

    # ---- section 4: the ranking
    rank = ["| 排名 | 偏移 | 输入到输出的单元延迟不同的行 | 布线延迟不同的行 | 网内延迟变化不一致的网 | 时序检查弧不同的行 | lane 上下路时间差的最大变化 (ps) | 交付为 |",
            "|---|---|---|---|---|---|---|---|"]
    chosen_dy = dict((c["dY"], c["name"]) for c in sel["copies"])
    for i, r in enumerate(sel["ranked_offsets"]):
        rank.append("| %d | (0,%s) | %d | %d | %d | %d | %d | %s |" % (
            i + 1, fd(r["dY"]), r["arcs"], r["net_rows"], r["skew_nets"], r["checks"], r["race_change_max_abs_ps"],
            chosen_dy.get(r["dY"], "—")))
    lo = min(sel["ranked_offsets"], key=lambda r: r["race_change_max_abs_ps"])
    hi = max(sel["ranked_offsets"], key=lambda r: r["race_change_max_abs_ps"])
    section4 = (
        "对全部 %d 个合法偏移都做了完整构建和延迟表（`offsets/run_cands.sh`），然后按延迟表与原设计的差别从小到大排名（`scripts/select_copies.py`）："
        "先比输入脚到输出脚的单元延迟有多少行不同，再比布线延迟有多少行不同，再比网内各负载延迟变化不一致的网的数量，再比时序检查弧，最后看离 +50 的远近。取前三名。\n\n"
        "没有选中的偏移保留延迟表（`offsets/candidates/`）和构建日志，没有交付它们的 bitstream。全部数字在 `offsets/delay_deviation.json`。\n\n%s\n\n"
        "排名只看延迟表里有多少行不同。最后一列\"每条 lane 上下路时间差的变化\"（第 7.2 节）没有参与排名，但它更接近仲裁器真正比较的量：按它排，(0,%s) 最小（%d ps），(0,%s) 最大（%d ps）。"
        "如果你们更看重这个量，可以用同一套脚本另选；未选中的偏移需要重新生成并交付 bitstream。"
    ) % (len(sel["ranked_offsets"]), "\n".join(rank), fd(lo["dY"]), lo["race_change_max_abs_ps"], fd(hi["dY"]), hi["race_change_max_abs_ps"])

    # ---- the copies table
    ct = ["| 副本 | 偏移 | bitstream | SHA-256（文件） | 配置数据的 SHA-256 | routed checkpoint 的 SHA-256 |", "|---|---|---|---|---|---|"]
    for n in names:
        c = reg["copies"][n]
        ct.append("| %s | (%s,%s) | `%s` | `%s` | `%s` | `%s` |" % (
            n, fd(c["offset"]["dX"]), fd(c["offset"]["dY"]), c["bitstream"]["file"], c["bitstream"]["sha256"],
            c["bitstream"]["config_data_sha256"], c["routed_checkpoint"]["sha256"]))
    copy_table = "\n".join(ct)

    # ---- section 7
    out = ["### 7.1 布线延迟", "",
           "每个副本里，同一条网对各个负载的延迟变化多半是一个常数。按网列出（ns，副本减原设计；完整的行在 `tables/comparison.json`）：", ""]
    for n in names:
        per_net = collections.defaultdict(list)
        for (net, drv, load), s in sorted(shifts[n].items()):
            per_net[net].append((load.split("/")[-1], s))
        out.append("**%s（%d 行，%d 条网）**\n" % (n, len(shifts[n]), len(per_net)))
        out += ["| 网 | 各负载的变化 (ns) |", "|---|---|"]
        out += ["| `%s` | %s |" % (short(net), "，".join("%s %s" % (pin, f2(s)) for pin, s in lst)) for net, lst in sorted(per_net.items())]
        out.append("")
    near_rows = sorted(set(y for n in names for (net, drv, load) in shifts[n] if group_of(net) == "near" for y in tys[net]))
    cross_rows = sorted(set(y for n in names for (net, drv, load) in shifts[n] if group_of(net) == "cross" for y in tys[net]))
    near_stages = sorted(set(int(re.search(r"_p\[(\d+)\]$", net).group(1)) for n in names for (net, drv, load) in shifts[n] if group_of(net) == "near"))
    lines = ["| 副本 | 跨 X9/X10 列的网（原位置在 tile 行 %s） | 其余网（原位置在 tile 行 %s；第 %s 级） | launch 网的长线 |" % (
                 "%d–%d" % (min(cross_rows), max(cross_rows)), "%d–%d" % (min(near_rows), max(near_rows)),
                 "、".join(str(s) for s in near_stages)),
             "|---|---|---|---|"]
    for n in names:
        g = collections.defaultdict(list)
        for (net, drv, load), s in shifts[n].items():
            g[group_of(net)].append((net, s))

        def span(k):
            v = [x[1] for x in g[k]]
            return "%d 条，%s 到 %s" % (len(set(x[0] for x in g[k])), f2(min(v)), f2(max(v))) if v else "不变"
        lines.append("| %s (0,%s) | %s | %s | %s |" % (n, fd(dY[n]), span("cross"), span("near"), span("launch")))
    out += ["哪一些网变了，取决于副本落在哪一带：", ""] + lines + [""]
    out += [
        "原因不是布线变了（布线节点是精确平移的），也不是串扰或周围逻辑的重新布线。`delay_difference/` 里的隔离实验是在 copy1 上做的：", "",
        "- 把搬移范围以外的所有网都拆掉布线、重新打开 checkpoint 再算，这些延迟一个数都不变（`si_test5.txt`）；再把别的搬移网也拆掉，整块芯片上只剩 3 条有布线的网，还是不变（`si_test7*.out`）。",
        "- 在原位置上把其余逻辑重新布局布线一遍，原设计的这些延迟也不变（`../logs/c1/replica0/`）。",
        "- copy1 里的差别全部落在跨 X9 和 X10 这对 tile 列的连线上，加上 launch 网的长线；不跨这对列的网一行都不差（`compare_summary.txt` 末尾的分离检查：9 条跨的网全差，515 条不跨的全同）。`bot_p[11]` 跨了两次，差值正好是别人的两倍（−0.241 对 −0.116 到 −0.128）。",
        "- 搬移前后这些 tile 的类型相同；附近只有占位用的 `NULL/PCIE_NULL` 和 `PSS` 小 tile 在行分布上不同（`tile_rows.tsv`、`device_rows.tsv`）。", "",
        "所以这是 Vivado 2025.2 器件时序模型里连线延迟随位置的变化，不是这次搬移引入的；原设计自己的这些行是\"在 Y17 到 Y37 这一带\"的值。哪一类连线为什么随位置变，我没有查到器件数据层面的原因。", "",
        "### 7.2 对仲裁器的影响", "",
        "仲裁器比较的是每条 lane 上路和下路的到达时间。`scripts/delay_deviation.py` 算了两件事：launch 信号到 `u_launch_top` 和 `u_launch_bot` 的延迟差的变化，以及 64 级里每一级\"上路到自己的 mux 的 I0\"减\"下路到自己的 mux 的 I0\"的变化之和。合计如下（ps，正数表示上路相对变慢）：", "",
        "| lane | " + " | ".join(n for n in names) + " |", "|---|" + "---|" * len(names)]
    out += ["| %d | %s |" % (j, " | ".join("%s（最大单级 %s）" % (fmt_ps(race_of[n][j]), fmt_ps(stage_of[n][j])) for n in names)) for j in range(4)]
    out += ["", "这些数和同一块芯片一次上电到另一次上电的变化相比大不大，要看 Z2 的数据；这里只是把模型给的数列出来。", "", "### 7.3 单元延迟", ""]
    for n in names:
        if not arcs[n]:
            out.append("- %s：输入脚到输出脚的 1,566 行与原设计逐行相同。" % n)
        else:
            kinds = sorted(set("%s→%s" % (o[1].split("/")[-1], o[2].split("/")[-1]) for o, c in arcs[n]))
            stages = sorted(set(int(re.search(r"g_stage\[(\d+)\]", o[0]).group(1)) for o, c in arcs[n] if "g_stage" in o[0]))
            rng = [float(c[4]) - float(o[4]) for o, c in arcs[n]]
            out.append("- %s：有 %d 行不同，都是第 %s 级 mux 的 %s 弧，慢角最大延迟大了 %s 到 %s ns。这些选择端由搬移范围以外的挑战位逻辑驱动；"
                       "那些逻辑被重新放置和布线之后，到达这些引脚的转换变慢，这一条弧随之变大（`delay_difference/slew2_*.txt`：同一个单元上由搬移网驱动的 I0、I1 弧不变）。" % (
                           n, len(arcs[n]), "、".join(str(s) for s in stages), "、".join(kinds), f2(min(rng)), f2(max(rng))))
    out.append("")
    out.append("- 时序检查弧：每个副本都是 `oi_launch_r_reg` 的 C 对 R 两条不同（%s）。R 由搬移范围以外的复位网 `b_valid_i_1_n_0` 驱动，那条网被重新布线（`delay_difference/slews_*.txt`）。它们不是输入脚到输出脚的延迟。" % "；".join(
        "%s：原 %s，%s" % ({"setup": "recovery", "hold": "removal"}[o[3]], o[4], "，".join(
            "%s %s" % (n, x[1][4]) for n in names for x in checks[n] if x[0][0] == o[0] and x[0][3] == o[3]))
        for o, c in checks[names[0]]))
    section7 = "\n".join(out)

    text = (b / "scripts/README.template.md").read_text()
    fill = {
        "COPIES_SHORT": three, "BULLET_DELAY": bullet, "SECTION_4": section4, "COPY_TABLE": copy_table,
        "TABLE_HEADER": " | ".join(names), "TABLE_RULE": "---|" * len(names),
        "EXACT_ROW": " | ".join(["全部相同"] * len(names)), "NODES_ROW": " | ".join(["精确平移"] * len(names)),
        "FIXED_ROW": " | ".join("%d 条固定" % comp["copies"][n]["tables"]["nets"]["routes_fixed_in_copy"] for n in names) + "（原设计 0 条固定）",
        "ARCS_ROW": " | ".join("%d 行不同" % len(arcs[n]) for n in names),
        "CHECKS_ROW": " | ".join("%d 行不同" % len(checks[n]) for n in names),
        "NETROWS_ROW": " | ".join("%d 行不同" % len(shifts[n]) for n in names),
        "SECTION_7": section7,
    }
    for k, v in fill.items():
        text = text.replace("{%s}" % k, v)
    left = sorted(set(re.findall(r"\{[A-Z0-9_]+\}", text)))
    if left:
        raise SystemExit("placeholders left: %r" % left)
    (b / "README.md").write_text(text)
    print("README filled: %s" % three)
    return 0


if __name__ == "__main__":
    sys.exit(main())
