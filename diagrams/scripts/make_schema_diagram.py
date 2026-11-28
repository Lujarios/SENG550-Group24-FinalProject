"""Draws the database schema diagram from db/schema.sql (docs/figures/db_schema.png).

Owner: Youssef
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Patch

DIAGRAMS_DIR = Path(__file__).resolve().parents[1]  # diagrams/
REPO_ROOT = DIAGRAMS_DIR.parent


@dataclass
class Column:
    name: str
    sql_type: str
    is_pk: bool = False
    references: tuple[str, str] | None = None  # (table, column)


@dataclass
class Table:
    name: str
    columns: list[Column] = field(default_factory=list)

    def column(self, name: str) -> Column:
        return next(c for c in self.columns if c.name == name)


_TYPE_END = re.compile(r"\b(NOT NULL|NULL|PRIMARY KEY|REFERENCES|CHECK|DEFAULT|UNIQUE|GENERATED)\b", re.I)
_TABLE_START = re.compile(r"CREATE TABLE(?: IF NOT EXISTS)?\s+(\w+)\s*\(", re.I)
_TABLE_CONSTRAINT = re.compile(r"^(CONSTRAINT|PRIMARY KEY|UNIQUE|FOREIGN KEY|CHECK)\b", re.I)
_REFERENCES = re.compile(r"REFERENCES\s+(\w+)\s*\(\s*(\w+)\s*\)", re.I)
_PK_LIST = re.compile(r"PRIMARY KEY\s*\(([^)]*)\)", re.I)


def parse_schema(sql: str) -> list[Table]:
    """Return the tables defined in a schema file, in file order.

    The schema keeps one column per line, so the parser works line by line.
    Splitting on commas would break on CHECK (x IN ('a', 'b')).
    """
    tables: list[Table] = []
    current: Table | None = None

    for raw_line in sql.splitlines():
        line = raw_line.split("--")[0].strip() 
        if not line:
            continue

        start = _TABLE_START.match(line)
        if start:
            current = Table(start.group(1))
            continue
        if current is None:
            continue 
        if line.startswith(")"):  
            tables.append(current)
            current = None
            continue

        line = line.rstrip(",")
        if _TABLE_CONSTRAINT.match(line):
            pk = _PK_LIST.search(line)
            if pk:
                for name in pk.group(1).split(","):
                    current.column(name.strip()).is_pk = True
            continue

        name, _, rest = line.partition(" ")
        rest = rest.strip()
        type_end = _TYPE_END.search(rest)
        sql_type = (rest[: type_end.start()] if type_end else rest).strip().lower()
        ref = _REFERENCES.search(rest)
        current.columns.append(
            Column(
                name=name,
                sql_type=sql_type,
                is_pk=bool(re.search(r"PRIMARY KEY", rest, re.I)),
                references=(ref.group(1), ref.group(2)) if ref else None,
            )
        )
    return tables


GROUPS = {
    "Network (EPANET model)": ("#3B6FA0", ["network_nodes", "network_links"]),
    "Sensors and readings": ("#1F8A70", ["sensors", "readings"]),
    "Leak ground truth": ("#B7791F", ["leak_events", "leak_flows"]),
    "Detection results": ("#7A4FA3", ["detection_runs", "alarm_episodes", "alarms"]),
}
DIAGRAM_COLUMNS = [
    ["network_nodes", "sensors", "readings"],
    ["network_links", "leak_events", "leak_flows"],
    ["detection_runs", "alarm_episodes", "alarms"],
]
SAME_COLUMN_SIDE = {0: "right", 1: "right", 2: "left"}

BOX_W = 3.3      
HEADER_H = 0.44  
ROW_H = 0.30    
GAP_X = 1.9      
GAP_Y = 0.55     
LANE_FIRST = 0.35 
LANE_STEP = 0.24   
UNGROUPED_COLOR = "#6B7280"


@dataclass
class Box:
    table: Table
    col: int
    x: float      
    y_top: float  

    @property
    def height(self) -> float:
        return HEADER_H + ROW_H * len(self.table.columns)

    def row_y(self, column_name: str) -> float:
        """Vertical centre of one column row."""
        index = [c.name for c in self.table.columns].index(column_name)
        return self.y_top - HEADER_H - ROW_H * (index + 0.5)


def layout(tables: list[Table]) -> dict[str, Box]:
    by_name = {t.name: t for t in tables}
    columns = [[name for name in col if name in by_name] for col in DIAGRAM_COLUMNS]
    placed = {name for col in columns for name in col}
    columns[-1] += [t.name for t in tables if t.name not in placed]

    boxes: dict[str, Box] = {}
    for col_index, names in enumerate(columns):
        y = 0.0
        for name in names:
            boxes[name] = Box(by_name[name], col_index, x=col_index * (BOX_W + GAP_X), y_top=y)
            y -= boxes[name].height + GAP_Y
    return boxes


def group_color(table_name: str) -> str:
    for color, names in GROUPS.values():
        if table_name in names:
            return color
    return UNGROUPED_COLOR




def draw_table(ax, box: Box) -> None:
    color = group_color(box.table.name)
    ax.add_patch(FancyBboxPatch((box.x, box.y_top - box.height), BOX_W, box.height,
                                boxstyle="round,pad=0,rounding_size=0.06",
                                facecolor="white", edgecolor=color, linewidth=1.2, zorder=2))
    ax.add_patch(FancyBboxPatch((box.x, box.y_top - HEADER_H), BOX_W, HEADER_H,
                                boxstyle="round,pad=0,rounding_size=0.06",
                                facecolor=color, edgecolor=color, linewidth=1.2, zorder=3))
    ax.text(box.x + BOX_W / 2, box.y_top - HEADER_H / 2, box.table.name, color="white",
            fontsize=9.5, fontweight="bold", ha="center", va="center", zorder=4)

    for i, col in enumerate(box.table.columns):
        y = box.row_y(col.name)
        if i % 2 == 1:  
            ax.add_patch(plt.Rectangle((box.x + 0.03, y - ROW_H / 2), BOX_W - 0.06, ROW_H,
                                       facecolor="#F3F4F6", edgecolor="none", zorder=2.5))
        tag = " ".join(t for t, on in (("PK", col.is_pk), ("FK", col.references)) if on)
        ax.text(box.x + 0.10, y, tag, fontsize=6.3, fontweight="bold", color=color,
                ha="left", va="center", zorder=4)
        ax.text(box.x + 0.62, y, col.name, fontsize=8, ha="left", va="center", zorder=4,
                fontweight="bold" if col.is_pk else "normal", color="#111827")
        ax.text(box.x + BOX_W - 0.10, y, col.sql_type, fontsize=7, ha="right", va="center",
                zorder=4, color="#6B7280")


def draw_foreign_keys(ax, boxes: dict[str, Box]) -> int:
    lanes_used: dict[int, int] = {} 
    count = 0

    def next_lane_x(gap: int) -> float:
        k = lanes_used.get(gap, 0)
        lanes_used[gap] = k + 1
        return gap * (BOX_W + GAP_X) + BOX_W + LANE_FIRST + LANE_STEP * k

    for src in boxes.values():
        for col in src.table.columns:
            if col.references is None or col.references[0] not in boxes:
                continue
            dst = boxes[col.references[0]]
            y_from, y_to = src.row_y(col.name), dst.row_y(col.references[1])

            if dst.col > src.col:            
                x_from, x_to, gap = src.x + BOX_W, dst.x, src.col
            elif dst.col < src.col:        
                x_from, x_to, gap = src.x, dst.x + BOX_W, dst.col
            elif SAME_COLUMN_SIDE.get(src.col, "right") == "right":
                x_from, x_to, gap = src.x + BOX_W, dst.x + BOX_W, src.col
            else:
                x_from, x_to, gap = src.x, dst.x, src.col - 1
            lane_x = next_lane_x(gap)

            color = group_color(src.table.name)
            ax.plot([x_from, lane_x, lane_x], [y_from, y_from, y_to], color=color,
                    linewidth=1.1, solid_capstyle="round", zorder=1)
            ax.annotate("", xy=(x_to, y_to), xytext=(lane_x, y_to), zorder=1,
                        arrowprops=dict(arrowstyle="-|>", color=color, linewidth=1.1,
                                        shrinkA=0, shrinkB=0, mutation_scale=9))
            ax.plot([x_from], [y_from], marker="o", markersize=3, color=color, zorder=5)
            count += 1
    return count


def draw(tables: list[Table], out_path: Path, title: str | None) -> int:
    boxes = layout(tables)
    x_max = max(b.x for b in boxes.values()) + BOX_W
    y_min = min(b.y_top - b.height for b in boxes.values())

    scale = 0.92  # inches per diagram unit
    fig, ax = plt.subplots(figsize=((x_max + 1.2) * scale, (-y_min + 1.6) * scale))
    for box in boxes.values():
        draw_table(ax, box)
    n_fk = draw_foreign_keys(ax, boxes)

    handles = [Patch(facecolor=color, label=label) for label, (color, names) in GROUPS.items()
               if any(n in boxes for n in names)]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 0.03), ncol=len(handles),
              frameon=False, fontsize=8.5, handlelength=1.2, columnspacing=1.8)
    ax.text(x_max / 2, y_min - 0.55,
            "PK = primary key    FK = foreign key    arrows point from the referencing column to the referenced column",
            fontsize=7.5, color="#6B7280", ha="center", va="center")
    if title:
        ax.set_title(title, fontsize=12, fontweight="bold", pad=10)

    ax.set_xlim(-0.6, x_max + 0.6)
    ax.set_ylim(y_min - 0.9, 0.3)
    ax.set_aspect("equal")
    ax.axis("off")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return n_fk


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw the diagram")
    parser.add_argument("--schema", type=Path, default=REPO_ROOT / "db" / "schema.sql")
    parser.add_argument("--out", type=Path, default=DIAGRAMS_DIR / "docs" / "figures" / "db_schema.png")
    parser.add_argument("--title", default=None, help="optional title drawn above the diagram")
    args = parser.parse_args()

    tables = parse_schema(args.schema.read_text(encoding="utf-8"))
    n_fk = draw(tables, args.out, args.title)

    print(f"Parsed {args.schema}: {len(tables)} tables, "
          f"{sum(len(t.columns) for t in tables)} columns, {n_fk} foreign keys")
    for t in tables:
        pk = ", ".join(c.name for c in t.columns if c.is_pk)
        print(f"  {t.name:<16} {len(t.columns):>2} columns   PK ({pk})")
    print(f"Saved {args.out}")

if __name__ == "__main__":
    main()
