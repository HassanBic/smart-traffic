"""Generates the four-way intersection for SUMO (nodes, edges, connections,
vehicle types and routes) and compiles it with netconvert."""
import os
import subprocess
from pathlib import Path

from ..config import LEFT_HAND_TRAFFIC, ROAD_LENGTH, SUMO_DIR

APPROACHES = ["N", "E", "S", "W"]
MOVES = ["straight", "left", "right"]
# Where a vehicle ends up: DEST[approach][movement] -> exit road
DEST = {
    "N": {"straight": "S", "left": "E", "right": "W"},
    "E": {"straight": "W", "left": "S", "right": "N"},
    "S": {"straight": "N", "left": "W", "right": "E"},
    "W": {"straight": "E", "left": "N", "right": "S"},
}
COORDS = {"N": (0, 1), "E": (1, 0), "S": (0, -1), "W": (-1, 0)}

NORMAL_TYPES = {"car": 0.60, "motorcycle": 0.25, "truck": 0.10, "bus": 0.05}
# Lower number = higher priority.
EMERGENCY_TYPES = {
    "ambulance": {"priority": 1, "label": "Ambulance"},
    "security": {"priority": 2, "label": "Elite force / security"},
    "police": {"priority": 3, "label": "Police"},
    "fire": {"priority": 3, "label": "Fire & rescue"},
}

VTYPES_XML = """
    <vType id="car" vClass="passenger" length="4.5" maxSpeed="16" accel="2.6" decel="4.5" sigma="0.5"/>
    <vType id="motorcycle" vClass="motorcycle" length="2.2" width="0.9" maxSpeed="18" accel="3.5" decel="6" sigma="0.6" minGap="1"/>
    <vType id="truck" vClass="truck" length="8" maxSpeed="12" accel="1.3" decel="4" sigma="0.5"/>
    <vType id="bus" vClass="bus" length="12" maxSpeed="12" accel="1.2" decel="4" sigma="0.5"/>
    <vType id="ambulance" vClass="emergency" length="6" maxSpeed="22" accel="3" decel="6" sigma="0.2" speedFactor="1.4" guiShape="emergency"/>
    <vType id="security" vClass="emergency" length="5.5" maxSpeed="22" accel="3" decel="6" sigma="0.2" speedFactor="1.4" guiShape="emergency"/>
    <vType id="police" vClass="emergency" length="4.8" maxSpeed="22" accel="3.2" decel="6" sigma="0.2" speedFactor="1.4" guiShape="police"/>
    <vType id="fire" vClass="emergency" length="8" maxSpeed="20" accel="2.2" decel="5" sigma="0.2" speedFactor="1.3" guiShape="firebrigade"/>
"""


def sumo_binary(name: str) -> str:
    """Finds sumo / netconvert from the pip package or a system install."""
    home = os.environ.get("SUMO_HOME")
    if not home:
        try:
            import sumo  # provided by `pip install eclipse-sumo`
            home = sumo.SUMO_HOME
            os.environ["SUMO_HOME"] = home
        except ImportError:
            return name  # hope it is on PATH
    exe = name + (".exe" if os.name == "nt" else "")
    path = Path(home) / "bin" / exe
    return str(path) if path.exists() else name


def build_network(force: bool = False) -> dict:
    """Writes the SUMO input files (once) and returns their paths."""
    tag = "lh" if LEFT_HAND_TRAFFIC else "rh"
    net = SUMO_DIR / f"intersection_{tag}.net.xml"
    rou = SUMO_DIR / "routes.rou.xml"
    if net.exists() and rou.exists() and not force:
        return {"net": str(net), "routes": str(rou)}

    L = ROAD_LENGTH
    nodes = ['<nodes>', '  <node id="C" x="0" y="0" type="traffic_light"/>']
    edges = ['<edges>']
    for a, (x, y) in COORDS.items():
        nodes.append(f'  <node id="{a}" x="{x * L}" y="{y * L}" type="priority"/>')
        edges.append(f'  <edge id="{a}_in" from="{a}" to="C" numLanes="3" speed="13.89"/>')
        edges.append(f'  <edge id="{a}_out" from="C" to="{a}" numLanes="3" speed="13.89"/>')
    nodes.append('</nodes>')
    edges.append('</edges>')

    # One dedicated lane per movement. Lane 0 is the kerb-side lane.
    kerb_turn, cross_turn = ("left", "right") if LEFT_HAND_TRAFFIC else ("right", "left")
    lane_of = {kerb_turn: 0, "straight": 1, cross_turn: 2}
    cons = ['<connections>']
    for a in APPROACHES:
        for m in MOVES:
            cons.append(f'  <connection from="{a}_in" to="{DEST[a][m]}_out" '
                        f'fromLane="{lane_of[m]}" toLane="{lane_of[m]}"/>')
    cons.append('</connections>')

    routes = ['<routes>', VTYPES_XML]
    for a in APPROACHES:
        for m in MOVES:
            routes.append(f'    <route id="{a}_{m}" edges="{a}_in {DEST[a][m]}_out"/>')
    routes.append('</routes>')

    nod_f, edg_f, con_f = (SUMO_DIR / f"x.{k}.xml" for k in ("nod", "edg", "con"))
    nod_f.write_text("\n".join(nodes))
    edg_f.write_text("\n".join(edges))
    con_f.write_text("\n".join(cons))
    rou.write_text("\n".join(routes))

    cmd = [sumo_binary("netconvert"), "-n", str(nod_f), "-e", str(edg_f), "-x", str(con_f),
           "-o", str(net), "--no-turnarounds", "true", "--tls.default-type", "static",
           "--no-warnings", "true", "--offset.disable-normalization", "true"]
    if LEFT_HAND_TRAFFIC:
        cmd += ["--lefthand", "true"]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise RuntimeError("SUMO was not found. Run: pip install eclipse-sumo") from exc
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"netconvert failed: {exc.stderr[-400:]}") from exc
    return {"net": str(net), "routes": str(rou)}
