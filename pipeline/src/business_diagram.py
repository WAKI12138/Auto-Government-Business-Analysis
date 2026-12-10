"""Business-oriented swimlane layout, shared by Draw.io and SVG views.

Only supplied nodes and edges are drawn. Geometry is computed from the graph;
the input model, its evidence and its approval status are never changed.
"""
from __future__ import annotations

import heapq
import math
import xml.etree.ElementTree as ET
from collections import defaultdict, deque

VERSION = '3.6-round-preview'
LANE_WIDTH = 440
BRANCH_BANDS = True
LEFT = 20
LANE_TOP = 160
HEADER_HEIGHT = 90
FONT = 32


def lines(text, limit=10):
    """Wrap CJK at readable widths, keeping closing punctuation off line starts."""
    text = str(text).strip()
    result = []
    for paragraph in text.split('\n'):
        current, width = '', 0
        for char in paragraph:
            advance = 0.55 if ord(char) < 128 else 1
            if width+advance > limit and current and char not in '，。；：！？、）》】”’）':
                result.append(current)
                current, width = '', 0
            current += char
            width += advance
        if current:
            result.append(current)
    return result or ['']


def node_text(node):
    if node['type'] in ('start', 'end'):
        return ''
    details = node.get('details', {})
    value=str(details.get('outputs') if node['type'] == 'result' and details.get('outputs')
               else details.get('action') or node['label'])
    return (node['scope_caption']+'\n' if node.get('scope_caption') else '')+value


def graph_order(model):
    nodes = {n['node_id']: n for n in model['nodes']}
    if len(nodes) != len(model['nodes']):
        raise ValueError('重复节点ID')
    outgoing, incoming = defaultdict(list), defaultdict(list)
    edge_ids = set()
    for e in model['edges']:
        if e['edge_id'] in edge_ids or e['source'] not in nodes or e['target'] not in nodes:
            raise ValueError('连线ID重复或端点缺失')
        edge_ids.add(e['edge_id'])
        outgoing[e['source']].append(e)
        incoming[e['target']].append(e)
    # Back edges are routed separately; they do not make a new business step.
    state, back = {}, set()
    def visit(n):
        state[n] = 1
        for e in outgoing[n]:
            if state.get(e['target']) == 1:
                back.add(e['edge_id'])
            elif not state.get(e['target']):
                visit(e['target'])
        state[n] = 2
    for n in [i for i in nodes if not incoming[i]]+list(nodes):
        if not state.get(n):
            visit(n)
    degree = {n: sum(e['edge_id'] not in back for e in incoming[n]) for n in nodes}
    queue = deque(n for n in nodes if degree[n] == 0)
    order = []
    while queue:
        n = queue.popleft()
        order.append(n)
        for e in outgoing[n]:
            if e['edge_id'] in back:
                continue
            degree[e['target']] -= 1
            if degree[e['target']] == 0:
                queue.append(e['target'])
    if len(order) != len(nodes):
        raise ValueError('无法计算图形顺序')
    return nodes, outgoing, incoming, back, order


def _lane_chain(start, lane, outgoing, incoming, lane_of):
    """同一泳道内的连续链段：遇换道、分叉或汇聚即停。"""
    chain, seen, cur = [], set(), start
    while cur not in seen and lane_of[cur] == lane:
        seen.add(cur)
        chain.append(cur)
        outs = outgoing[cur]
        if len(outs) != 1:
            break
        nxt = outs[0]['target']
        if lane_of[nxt] != lane:
            break
        if len(incoming[nxt]) > 1:
            chain.append(nxt)
            break
        cur = nxt
    return chain


def _apply_branch_bands(nodes, outgoing, incoming, ranks, order):
    """把同一泳道内互斥分支的两条链各排成一段连续纵向区间，避免上下交错。

    只调整纵向序号（随后换算为坐标）与同泳道冲突顺延，不改节点、主体、条件或证据。
    """
    lane_of = {nid: n['lane_id'] for nid, n in nodes.items()}
    index = {nid: i for i, nid in enumerate(order)}
    ranks = dict(ranks)
    for decision in sorted([n for n in nodes if nodes[n]['type'] == 'decision' and len(outgoing[n]) == 2],
                           key=lambda n: (ranks[n], n)):
        lane = lane_of[decision]
        chains = [_lane_chain(e['target'], lane, outgoing, incoming, lane_of) for e in outgoing[decision]]
        if any(not chain for chain in chains):
            continue
        shared = set(chains[0]) & set(chains[1])
        chains = [[nid for nid in chain if nid not in shared] for chain in chains]
        if not chains[0] or not chains[1]:
            continue
        block = chains[0] + chains[1]
        if len(set(block)) != len(block):
            continue
        base = ranks[decision] + 1
        a_max = max(ranks[nid] for nid in chains[0])
        b_min = min(ranks[nid] for nid in chains[1])
        for offset, nid in enumerate(chains[0]):
            ranks[nid] = base + offset
            a_max = max(a_max, ranks[nid])
        target = a_max + 2
        delta = 0 if b_min >= target else target - b_min
        for offset, nid in enumerate(chains[1]):
            ranks[nid] = b_min + delta + offset
        occupied = {}
        for nid in sorted([n for n in nodes if lane_of[n] == lane], key=lambda n: (ranks[n], index.get(n, 0))):
            rank = ranks[nid]
            while rank in occupied:
                rank += 1
            occupied[rank] = nid
            ranks[nid] = rank
    for nid in nodes:
        if len(outgoing[nid]) != 1:
            continue
        end = outgoing[nid][0]['target']
        if nodes[end]['type'] != 'end' or lane_of[end] != lane_of[nid] or len(incoming[end]) != 1:
            continue
        rank = ranks[nid] + 1
        while any(other != end and other_rank == rank and lane_of[other] == lane_of[end]
                  for other, other_rank in ranks.items()):
            rank += 1
        ranks[end] = rank
    return ranks


def positions(model, compact_branches=False):
    nodes, outgoing, incoming, back, order = graph_order(model)
    lane_order = {l['lane_id']: i for i, l in enumerate(model['lanes'])}
    if any(n['lane_id'] not in lane_order for n in nodes.values()):
        raise ValueError('节点缺少对应泳道')
    same_row = set()
    for n in nodes.values():
        if n['type'] != 'decision' or len(outgoing[n['node_id']]) != 2:
            continue
        # A short correction branch may sit beside its decision. Its merge
        # stays below both predecessors. No text-based inference of new edges.
        first, second = outgoing[n['node_id']]
        for branch, main in [(first, second), (second, first)]:
            child = branch['target']
            if (nodes[child]['lane_id'] != n['lane_id'] and len(incoming[child]) == 1
                    and len(outgoing[child]) == 1 and nodes[child]['type'] == 'activity'
                    and any(e['source'] == outgoing[child][0]['target'] for e in incoming[n['node_id']])):
                # Put a correction activity beside its decision, keeping the
                # return path above and continuation below that branch row.
                same_row.add(branch['edge_id'])
            if (nodes[child]['lane_id'] != n['lane_id'] and len(incoming[child]) == 1
                    and len(outgoing[child]) == 1 and outgoing[child][0]['target'] == main['target']
                    and nodes[child]['type'] == 'activity'):
                if compact_branches:
                    same_row.add(branch['edge_id'])
    ranks, occupied = {}, {}
    for n in order:
        rank = max([0]+[ranks[e['source']]+(0 if e['edge_id'] in same_row else 1)
                        for e in incoming[n] if e['edge_id'] not in back])
        while occupied.get((nodes[n]['lane_id'], rank), n) != n:
            rank += 1
        ranks[n] = rank
        occupied[(nodes[n]['lane_id'], rank)] = n
        # Keep a supplied terminal circle directly below its own outcome.
        if len(outgoing[n]) == 1:
            end = outgoing[n][0]['target']
            if nodes[end]['type'] == 'end' and nodes[end]['lane_id'] == nodes[n]['lane_id'] and len(incoming[end]) == 1:
                occupied[(nodes[n]['lane_id'], rank+1)] = end
    if BRANCH_BANDS:
        ranks = _apply_branch_bands(nodes, outgoing, incoming, ranks, order)
    activity_height = max([112]+[len(lines(node_text(n)))*38+32 for n in nodes.values()
                                  if n['type'] not in ('start', 'end', 'decision')])
    sizes = {}
    for n in nodes.values():
        sizes[n['node_id']] = ((58, 58) if n['type'] in ('start', 'end') else
                              (240, max(140, len(lines(node_text(n), 7))*38+44)) if n['type'] == 'decision'
                              else (350, activity_height))
    row_heights = {r: max(sizes[n][1] for n in nodes if ranks[n] == r) for r in set(ranks.values())}
    row_y, y = {}, LANE_TOP+HEADER_HEIGHT+36
    for rank in sorted(row_heights):
        row_y[rank] = y
        y += row_heights[rank]+64
    boxes = {}
    for n in nodes.values():
        w, h = sizes[n['node_id']]
        row = ranks[n['node_id']]
        boxes[n['node_id']] = (LEFT+lane_order[n['lane_id']]*LANE_WIDTH+(LANE_WIDTH-w)/2,
                               row_y[row]+(row_heights[row]-h)/2, w, h)
    return boxes, max(420, y-60), back


def hits_box(a, b, box, margin=0):
    x, y, w, h = box
    x, y, w, h = x-margin, y-margin, w+2*margin, h+2*margin
    if a[0] == b[0]:
        return x < a[0] < x+w and max(min(a[1], b[1]), y) < min(max(a[1], b[1]), y+h)
    if a[1] == b[1]:
        return y < a[1] < y+h and max(min(a[0], b[0]), x) < min(max(a[0], b[0]), x+w)
    return True


def interaction(a, b, c, d, inclusive=False):
    overlap = ((a[0] == b[0] == c[0] == d[0] and max(min(a[1], b[1]), min(c[1], d[1])) < min(max(a[1], b[1]), max(c[1], d[1])))
               or (a[1] == b[1] == c[1] == d[1] and max(min(a[0], b[0]), min(c[0], d[0])) < min(max(a[0], b[0]), max(c[0], d[0]))))
    epsilon = 0.001 if inclusive else 0
    crossing = ((a[0] == b[0] and c[1] == d[1] and min(c[0], d[0]) < a[0] < max(c[0], d[0]) and min(a[1], b[1])-epsilon < c[1] < max(a[1], b[1])+epsilon)
                or (a[1] == b[1] and c[0] == d[0] and min(a[0], b[0])-epsilon < c[0] < max(a[0], b[0])+epsilon and min(c[1], d[1]) < a[1] < max(c[1], d[1])))
    return 100000 if overlap else 20000 if crossing else 0


def simplify(points):
    result = []
    for p in points:
        if result and p == result[-1]:
            continue
        if len(result) >= 2 and ((result[-2][0] == result[-1][0] == p[0]) or
                                 (result[-2][1] == result[-1][1] == p[1])):
            result[-1] = p
        else:
            result.append(p)
    return result


def find_path(start, end, boxes, used, lane_count):
    xs = {start[0], end[0]}
    ys = {start[1], end[1]}
    for x, y, w, h in boxes.values():
        xs.update((x-22, x+w+22, x+w/2))
        ys.update((y-35, y+h+35, y+h/2))
    for i in range(lane_count):
        xs.update((LEFT+i*LANE_WIDTH+18, LEFT+(i+1)*LANE_WIDTH-18))
    xs, ys = sorted(xs), sorted(ys)
    start_index, end_index = (xs.index(start[0]), ys.index(start[1])), (xs.index(end[0]), ys.index(end[1]))
    cost, previous = {(start_index[0], start_index[1], 0): 0}, {}
    heap = [(0, 0, (start_index[0], start_index[1], 0))]
    answer = None
    while heap:
        _, g, state = heapq.heappop(heap)
        if g != cost.get(state):
            continue
        ix, iy, direction = state
        if (ix, iy) == end_index:
            answer = state
            break
        a = (xs[ix], ys[iy])
        for dx, dy, axis in ((-1, 0, 1), (1, 0, 1), (0, -1, 2), (0, 1, 2)):
            nx, ny = ix+dx, iy+dy
            if not (0 <= nx < len(xs) and 0 <= ny < len(ys)):
                continue
            b = (xs[nx], ys[ny])
            if any(hits_box(a, b, box, 10) for box in boxes.values()):
                continue
            step = abs(b[0]-a[0])+abs(b[1]-a[1])+(60 if direction and direction != axis else 0)
            step += sum(interaction(a, b, c, d, inclusive=True) for c, d in used)
            new = (nx, ny, axis)
            ng = g+step
            if ng < cost.get(new, math.inf):
                cost[new] = ng
                previous[new] = state
                heuristic = abs(b[0]-end[0])+abs(b[1]-end[1])
                heapq.heappush(heap, (ng+heuristic, ng, new))
    if answer is None:
        raise ValueError('无法找到不穿节点的正交连线，请调整布局')
    path = []
    while answer is not None:
        path.append((xs[answer[0]], ys[answer[1]]))
        answer = previous.get(answer)
    return simplify(list(reversed(path)))


def route_edges(model, boxes):
    nodes = {n['node_id']: n for n in model['nodes']}
    ins, outs = defaultdict(list), defaultdict(list)
    for e in model['edges']:
        ins[e['target']].append(e)
        outs[e['source']].append(e)
    used, result, obstacles = [], {}, dict(boxes)
    def priority(e):
        a, b = boxes[e['source']], boxes[e['target']]
        distance=abs(a[0]+a[2]/2-b[0]-b[2]/2)+abs(a[1]+a[3]/2-b[1]-b[3]/2)
        # Lay the outside merge first, leaving an inner channel for the nearer
        # scoped entrance. The reverse order traps the far line above roots.
        if model.get('entry_scopes') and len(ins[e['target']])>1 and b[1]>a[1]:
            return (1,-distance)
        return (0 if nodes[e['target']]['type'] == 'end' else 1,
                distance)
    ports = {}
    for e in model['edges']:
        source, target = e['source'], e['target']
        x, y, w, h = boxes[source]
        tx, ty, tw, th = boxes[target]
        same_lane = nodes[source]['lane_id'] == nodes[target]['lane_id']
        side = -1 if tx+tw/2 < x+w/2 else 1
        if same_lane:
            output = (0.5, 1) if ty >= y else (1, 0.5)
            if nodes[source]['type'] == 'decision' and len(outs[source]) > 1:
                sibling = [other for other in outs[source] if other is not e]
                if ty < y or any(nodes[other['target']]['lane_id'] == nodes[source]['lane_id']
                                 and y <= boxes[other['target']][1] < ty for other in sibling):
                    # Keep a long bypass opposite the nearer branch's
                    # cross-lane handoff, so it does not enclose that handoff.
                    nearer = [other['target'] for other in sibling if y <= boxes[other['target']][1] < ty]
                    leaves_left = any(boxes[after['target']][0]+boxes[after['target']][2]/2 < x+w/2
                                      for child in nearer for after in outs[child])
                    output = (1 if leaves_left else 0, 0.5)
        else:
            output = (0 if side < 0 else 1, 0.5)
        if (not same_lane and nodes[source]['type'] == 'decision' and len(outs[source]) == 2
                and e.get('label') in ('否', '不通过') and ty > y):
            # Distinguish two branches aimed at the same neighboring lane.
            other = next(o for o in outs[source] if o is not e)
            if nodes[other['target']]['lane_id'] == nodes[target]['lane_id']:
                output = (0.5, 1)
        if same_lane or (len(ins[target]) == 1 and ty > y+h):
            entry = (0.5, 0)
        else:
            entry = (1 if side < 0 else 0, 0.5)
        if same_lane and ty > y+h and nodes[source]['type'] == nodes[target]['type'] == 'activity':
            between = [nid for nid, box in boxes.items()
                       if nodes[nid]['lane_id'] == nodes[source]['lane_id'] and y+h < box[1] < ty]
            if between:
                neighbors = ([other['source'] for child in between for other in ins[child]]
                             + [other['target'] for child in between for other in outs[child]]
                             + [other['source'] for other in ins[target]])
                left_count = sum(boxes[nid][0]+boxes[nid][2]/2 < x+w/2 for nid in neighbors)
                right_count = sum(boxes[nid][0]+boxes[nid][2]/2 > x+w/2 for nid in neighbors)
                bypass_side = 1 if left_count > right_count else 0
                output = (bypass_side, 0.5)
                entry = (bypass_side, 0.5)
        if ty < y:
            if len(ins[target]) > 1 and nodes[target]['type'] == 'activity' and nodes[source]['type'] == 'activity':
                entry = (0 if tx+tw/2 > x+w/2 else 1, 0.75)
                if not same_lane and nodes[source]['type'] == 'activity':
                    output = (0.5, 0)
            else:
                entry = (0, 0.5)
        if model.get('entry_scopes') and not same_lane and ty>y+h:
            # Parallel entrances occupy the same row. Descend into the free
            # inter-row band before crossing lanes; do not detour above roots.
            output,entry=(0.5,1),(0.5,0)
        # Separate multiple edges sharing a side on activity rectangles.
        if len(outs[source]) > 1 and nodes[source]['type'] != 'decision' and output[0] in (0, 1):
            output = (output[0], (outs[source].index(e)+1)/(len(outs[source])+1))
        ports[e['edge_id']] = [output, entry]
    # Incoming and outgoing lines share a rectangle's boundary. Allocate
    # distinct anchors on each side before routing; otherwise two independently
    # routed lines can be forced to share their final stub at a merge.
    sides = defaultdict(list)
    for e in model['edges']:
        for end_index, node_id in enumerate((e['source'], e['target'])):
            px, py = ports[e['edge_id']][end_index]
            side_name = 'top' if py == 0 else 'bottom' if py == 1 else 'left' if px == 0 else 'right'
            sides[node_id, side_name].append((e['edge_id'], end_index))
    for (node_id, side_name), endpoints in sides.items():
        if len(endpoints) < 2 or nodes[node_id]['type'] == 'decision':
            continue
        # Preserve already separate anchors unless two stubs actually coincide.
        anchors = [ports[eid][idx] for eid, idx in endpoints]
        if len(set(anchors)) == len(anchors):
            continue
        for index, (eid, endpoint) in enumerate(endpoints, 1):
            fraction = index/(len(endpoints)+1)
            ports[eid][endpoint] = ((fraction, 0) if side_name == 'top' else
                                    (fraction, 1) if side_name == 'bottom' else
                                    (0, fraction) if side_name == 'left' else (1, fraction))
    for e in sorted(model['edges'], key=priority):
        source, target = e['source'], e['target']
        x, y, w, h = boxes[source]
        tx, ty, tw, th = boxes[target]
        output, entry = ports[e['edge_id']]
        start = (x+w*output[0], y+h*output[1])
        end = (tx+tw*entry[0], ty+th*entry[1])
        def stub(point, port):
            return (point[0]+(-22 if port[0] == 0 else 22 if port[0] == 1 else 0),
                    point[1]+(-22 if port[1] == 0 else 22 if port[1] == 1 else 0))
        a, b = stub(start, output), stub(end, entry)
        middle = find_path(a, b, obstacles, used, len(model['lanes']))
        points = simplify([start]+middle+[end])
        if any(hits_box(p, q, box) for p, q in zip(points, points[1:]) for box in boxes.values()):
            raise ValueError('连线穿过节点：'+e['edge_id'])
        used.extend(zip(points, points[1:]))
        # Keep every meaningful supplied branch/return label; do not coerce
        # business conditions into a fixed yes/no vocabulary for presentation.
        label = e.get('label', '') if not e.get('structural') else ''
        if nodes[source]['type'] != 'decision' and not model.get('reference_source') and not e.get('details',{}).get('scope_label'):
            label = ''
        label_box = None
        if label:
            lw = max(48, len(label)*24+12)
            candidates = []
            for p, q in zip(points, points[1:]):
                if p[1] == q[1] and abs(p[0]-q[0]) >= lw+16:
                    for fraction in (0.3, 0.7, 0.5):
                        cx = p[0]+(q[0]-p[0])*fraction
                        if min(p[0], q[0])+lw/2+8 <= cx <= max(p[0], q[0])-lw/2-8:
                            candidates.append((cx-lw/2, p[1]-38, lw, 32))
                elif p[0] == q[0] and abs(p[1]-q[1]) >= 56:
                    for fraction in (0.25, 0.75, 0.5):
                        cy = p[1]+(q[1]-p[1])*fraction
                        candidates.extend([(p[0]+14, cy-16, lw, 32),
                                           (p[0]-lw-14, cy-16, lw, 32)])
            borders = [LEFT+i*LANE_WIDTH for i in range(len(model['lanes'])+1)]
            for candidate in candidates:
                lx, ly, ww, hh = candidate
                if lx < LEFT or lx+ww > LEFT+len(model['lanes'])*LANE_WIDTH:
                    continue
                if any(lx < border < lx+ww for border in borders):
                    continue
                if any(lx < bx+bw and lx+ww > bx and ly < by+bh and ly+hh > by for bx, by, bw, bh in obstacles.values()):
                    continue
                if any(hits_box(p, q, candidate) for p, q in used):
                    continue
                label_box = candidate
                break
            if label_box is None:
                raise ValueError('连线标签无安全位置：'+label+'；请调整布局')
            obstacles['label-'+e['edge_id']] = label_box
        result[e['edge_id']] = {'points': points, 'ports': (*output, *entry), 'label': label, 'label_box': label_box}
    return result


def plan_page(model):
    global BRANCH_BANDS
    try:
        boxes, height, back = positions(model)
        routes = route_edges(model, boxes)
    except ValueError:
        if not BRANCH_BANDS:
            raise
        # 分段排位若导致正交路由失败，退回旧排位，保证其它案件不受影响。
        saved = BRANCH_BANDS
        BRANCH_BANDS = False
        try:
            boxes, height, back = positions(model)
            routes = route_edges(model, boxes)
        finally:
            BRANCH_BANDS = saved
    width = len(model['lanes'])*LANE_WIDTH+40
    subtitle, foot = captions(model, True)
    title_height = max(76, len(lines('业务事项：'+model.get('page_title',model['item_text']), max(1,int((width-80)/36))))*47+20)
    subtitle_height = max(69, len(lines(subtitle, max(1,int((width-80)/24))))*32+20)
    foot_height = max(60, len(lines(foot, max(1,int((width-80)/20))))*26+20)
    shift = 15+title_height+subtitle_height-LANE_TOP
    if shift:
        boxes = {key:(x,y+shift,w,h) for key,(x,y,w,h) in boxes.items()}
        for route in routes.values():
            route['points'] = [(x,y+shift) for x,y in route['points']]
            if route['label_box']:
                x,y,w,h=route['label_box'];route['label_box']=(x,y+shift,w,h)
    return {'width': width, 'height': height+shift, 'lane_top':LANE_TOP+shift,
            'title_height':title_height, 'subtitle_height':subtitle_height, 'foot_height':foot_height,
            'boxes': boxes, 'routes': routes, 'back_edges': sorted(back)}


def geometry_issues(plan):
    """Check computed geometry, separately from business or visual approval."""
    issues, segments = [], []
    boxes, routes = plan['boxes'], plan['routes']
    def overlaps(a, b):
        x, y, w, h = a
        bx, by, bw, bh = b
        return x < bx+bw and bx < x+w and y < by+bh and by < y+h
    for i, (nid, box) in enumerate(boxes.items()):
        for other, obox in list(boxes.items())[i+1:]:
            if overlaps(box, obox):
                issues.append('node-overlap:'+nid+':'+other)
    labels = {eid: r['label_box'] for eid, r in routes.items() if r['label_box']}
    for eid, route in routes.items():
        for a, b in zip(route['points'], route['points'][1:]):
            if a[0] != b[0] and a[1] != b[1]:
                issues.append('non-orthogonal:'+eid)
            for nid, box in boxes.items():
                if hits_box(a, b, box):
                    issues.append('edge-through-node:'+eid+':'+nid)
            for label_id, box in labels.items():
                if hits_box(a, b, box):
                    issues.append('edge-through-label:'+eid+':'+label_id)
            for other, c, d in segments:
                if other != eid and interaction(a, b, c, d, inclusive=True):
                    issues.append('edge-intersection:'+eid+':'+other)
            segments.append((eid, a, b))
    for eid, box in labels.items():
        for nid, nbox in boxes.items():
            if overlaps(box, nbox):
                issues.append('label-over-node:'+eid+':'+nid)
        for other, obox in labels.items():
            if other > eid and overlaps(box, obox):
                issues.append('label-overlap:'+eid+':'+other)
    return sorted(set(issues))


def add(container, tag, **attrs):
    return ET.SubElement(container, tag, {k: str(v) for k, v in attrs.items()})


def captions(model, preview):
    if model.get('round_preview'):
        state = '缺口展示（非完整流程）' if model.get('preview_kind') == 'evidence-gap' else ('流程片段' if model.get('completeness') == 'partial' else '流程草图')
        return model['round_preview']+' · '+state+' · 待核验', '未批准；虚线为推断或待确认，孤立节点不表示先后关系，依据详见逐行记录'
    if model.get('reference_source'):
        return model.get('scenario', '参考图中的业务场景'), '参考图复现 · 仅验证绘图能力，未核验实际业务依据'
    state = '流程片段 · 待核验' if model.get('completeness') == 'partial' else ('流程草稿 · 待审核' if preview else '已审核逻辑')
    return state+('｜'+model['scenario'] if model.get('scenario') else ''), '虚线表示推断或待确认；依据、输入输出和系统核对详见逐行工作记录'


def drawio_page(mxfile, model, index, preview=True):
    plan = plan_page(model)
    width, height = plan['width'], plan['height']
    subtitle, foot = captions(model, preview)
    diagram = add(mxfile, 'diagram', id=f'page-{index}', name=model['page_name'])
    graph = add(diagram, 'mxGraphModel', grid=1, page=1, pageWidth=width, pageHeight=height+plan['foot_height']+24)
    root = add(graph, 'root')
    add(root, 'mxCell', id='0')
    add(root, 'mxCell', id='1', parent=0)
    base = 'whiteSpace=wrap;html=0;fontFamily=Microsoft YaHei;fontColor=#171717;strokeColor=#222222;fillColor=#ffffff;fontSize=32;'
    def vertex(cid, text, box, style='', tooltip=None):
        c = add(root, 'mxCell', id=cid, parent=1, vertex=1, value=text, style=base+style)
        if tooltip:
            c.set('tooltip', tooltip)
        x, y, w, h = box
        add(c, 'mxGeometry', x=x, y=y, width=w, height=h, **{'as': 'geometry'})
        return c
    vertex('title', '业务事项：'+model.get('page_title',model['item_text']), (LEFT, 15, width-40, plan['title_height']), 'fontSize=36;fontStyle=1;fillColor=#eeeeee;')
    vertex('status', subtitle, (LEFT, 15+plan['title_height'], width-40, plan['subtitle_height']), 'fontSize=24;fillColor=#f4f4f4;')
    lane_top = plan['lane_top']
    for i, lane in enumerate(model['lanes']):
        vertex('lane-'+lane['lane_id'], '', (LEFT+i*LANE_WIDTH, lane_top, LANE_WIDTH, height-lane_top))
        vertex('head-'+lane['lane_id'], '\n'.join(lines(lane['name'], 14)),
               (LEFT+i*LANE_WIDTH, lane_top, LANE_WIDTH, HEADER_HEIGHT), 'fontSize=28;fontStyle=1;fillColor=#dddddd;')
    for n in model['nodes']:
        kind = n['type']
        style = 'ellipse;' if kind in ('start', 'end') else 'rhombus;' if kind == 'decision' else 'rounded=1;arcSize=10;'
        if kind == 'end':
            style += 'strokeWidth=3;'
        if not n.get('structural') and n.get('evidence_status') in ('inferred', 'unresolved'):
            style += 'dashed=1;'
        if kind == 'decision':
            style += 'fontSize=28;'
        text = '\n'.join(lines(node_text(n), 6 if kind == 'decision' else 10))
        vertex(n['node_id'], text, plan['boxes'][n['node_id']], style,
               json_text(n.get('details', {})))
    for e in model['edges']:
        route = plan['routes'][e['edge_id']]
        ox, oy, ix, iy = route['ports']
        style = f'edgeStyle=orthogonalEdgeStyle;rounded=0;html=0;endArrow=block;endFill=1;fontSize=24;strokeColor=#222222;exitX={ox};exitY={oy};entryX={ix};entryY={iy};exitPerimeter=0;entryPerimeter=0;jettySize=0;'
        if e.get('evidence_status') in ('inferred', 'unresolved'):
            style += 'dashed=1;'
        cell = add(root, 'mxCell', id=e['edge_id'], parent=1, edge=1, source=e['source'], target=e['target'], value='', style=style)
        geometry = add(cell, 'mxGeometry', relative=1, **{'as': 'geometry'})
        if len(route['points']) > 2:
            points = add(geometry, 'Array', **{'as': 'points'})
            for x, y in route['points'][1:-1]:
                add(points, 'mxPoint', x=x, y=y)
        if route['label_box']:
            # A child label keeps association with its edge while its absolute
            # position is deterministic and clear of lane borders and paths.
            label = add(root, 'mxCell', id='label-'+e['edge_id'], parent=e['edge_id'], vertex=1,
                        connectable=0, value=route['label'], style='text;html=0;align=center;verticalAlign=middle;whiteSpace=wrap;fontFamily=Microsoft YaHei;fontSize=24;strokeColor=none;fillColor=#ffffff;')
            x, y, w, h = route['label_box']
            add(label, 'mxGeometry', x=x, y=y, width=w, height=h, **{'as': 'geometry'})
    if not model['nodes']:
        vertex('empty-state', '现有材料尚不足以绘制流程', (40, lane_top+HEADER_HEIGHT+40, width-80, 80), 'strokeColor=none;')
    vertex('notes', foot, (LEFT, height+12, width-40, plan['foot_height']), 'strokeColor=none;fontSize=20;align=left;')
    return plan


def json_text(value):
    import json
    return json.dumps(value, ensure_ascii=False)


def svg_page(model, preview=True):
    plan = plan_page(model)
    width, height = plan['width'], plan['height']
    root = ET.Element('svg', {'xmlns': 'http://www.w3.org/2000/svg', 'viewBox': f"0 0 {width} {height+plan['foot_height']+24}", 'role': 'img'})
    defs = add(root, 'defs')
    marker = add(defs, 'marker', id='arrow', markerWidth=9, markerHeight=7, refX=8, refY=3.5, orient='auto')
    add(marker, 'path', d='M0,0 L9,3.5 L0,7 Z', fill='#222')
    add(root, 'rect', x=0, y=0, width=width, height=height+plan['foot_height']+24, fill='white')
    def text(value, box, size=FONT, columns=10, bold=False):
        x, y, w, h = box
        split = lines(value, columns)
        t = add(root, 'text', x=x+w/2, y=y+h/2+size*0.35-(len(split)-1)*size*0.65,
                fill='#171717', **{'text-anchor': 'middle', 'font-size': size,
                'font-family': 'Microsoft YaHei,sans-serif', 'font-weight': 'bold' if bold else 'normal'})
        for i, line in enumerate(split):
            add(t, 'tspan', x=x+w/2, dy=0 if i == 0 else size*1.3).text = line
    add(root, 'rect', x=LEFT, y=15, width=width-40, height=plan['title_height'], fill='#eee', stroke='#222')
    text('业务事项：'+model.get('page_title',model['item_text']), (LEFT, 15, width-40, plan['title_height']), 36, max(1, int((width-80)/36)), True)
    subtitle, foot = captions(model, preview)
    text(subtitle, (LEFT, 15+plan['title_height'], width-40, plan['subtitle_height']), 24, max(1, int((width-80)/24)))
    lane_top = plan['lane_top']
    for i, lane in enumerate(model['lanes']):
        x = LEFT+i*LANE_WIDTH
        add(root, 'rect', x=x, y=lane_top, width=LANE_WIDTH, height=height-lane_top, fill='white', stroke='#222')
        add(root, 'rect', x=x, y=lane_top, width=LANE_WIDTH, height=HEADER_HEIGHT, fill='#ddd', stroke='#222')
        text(lane['name'], (x, lane_top, LANE_WIDTH, HEADER_HEIGHT), 28, 14, True)
    for e in model['edges']:
        points = plan['routes'][e['edge_id']]['points']
        attrs = {'fill': 'none', 'stroke': '#222', 'stroke-width': 1.5, 'marker-end': 'url(#arrow)'}
        if e.get('evidence_status') in ('inferred', 'unresolved'):
            attrs['stroke-dasharray'] = '6 4'
        add(root, 'path', d='M'+' L'.join(f'{x},{y}' for x, y in points), **attrs)
    for n in model['nodes']:
        x, y, w, h = plan['boxes'][n['node_id']]
        attrs = {'fill': 'white', 'stroke': '#222', 'stroke-width': 3 if n['type'] == 'end' else 1.5}
        if not n.get('structural') and n.get('evidence_status') in ('inferred', 'unresolved'):
            attrs['stroke-dasharray'] = '6 4'
        if n['type'] in ('start', 'end'):
            add(root, 'ellipse', cx=x+w/2, cy=y+h/2, rx=w/2, ry=h/2, **attrs)
        elif n['type'] == 'decision':
            add(root, 'polygon', points=f'{x+w/2},{y} {x+w},{y+h/2} {x+w/2},{y+h} {x},{y+h/2}', **attrs)
        else:
            add(root, 'rect', x=x, y=y, width=w, height=h, rx=12, **attrs)
        text(node_text(n), (x, y, w, h), size=28 if n['type'] == 'decision' else FONT, columns=6 if n['type'] == 'decision' else 10)
    for route in plan['routes'].values():
        if route['label_box']:
            x, y, w, h = route['label_box']
            add(root, 'rect', x=x, y=y, width=w, height=h, fill='white')
            text(route['label'], (x, y, w, h), 24, 30)
    if not model['nodes']:
        text('现有材料尚不足以绘制流程', (40, lane_top+HEADER_HEIGHT+40, width-80, 80), 28, 24)
    text(foot, (LEFT, height+12, width-40, plan['foot_height']), 20, max(1, int((width-80)/20)))
    return ET.tostring(root, encoding='unicode')
