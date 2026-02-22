import os
import webbrowser
import math


def build_er_svg(positions, entities, relationships, filename="er_diagram.svg"):
    # UI Constants (Chen's Notation)
    entity_w, entity_h = 160, 60
    attr_rx, attr_ry = 70, 35
    rel_size = 60 # half-width of diamond
    
    if not positions:
        min_x, max_x, min_y, max_y = 0, 1600, 0, 900
    else:
        # Calculate bounding box from positions
        padding = 150 # allow room for shapes to extend past their center points
        min_x = min(p[0] for p in positions.values()) - padding
        max_x = max(p[0] for p in positions.values()) + padding
        min_y = min(p[1] for p in positions.values()) - padding
        max_y = max(p[1] for p in positions.values()) + padding

    vb_w = max_x - min_x
    vb_h = max_y - min_y

    # Colors (Matching the requested academic style)
    color_bg = "#FFFFFF"
    color_line = "#2C3E50"        # Professional dark gray/blue
    color_entity_bg = "#C8E6C9"   # Light green
    color_attr_bg = "#E1F5FE"     # Teal/light blue
    color_rel_bg = "#FFE0B2"      # Orange
    color_text = "#1E293B"

    svg = f'''<svg viewBox="{min_x} {min_y} {vb_w} {vb_h}" xmlns="http://www.w3.org/2000/svg">
    <defs>
        <!-- Soft Shadow -->
        <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">
            <feGaussianBlur in="SourceAlpha" stdDeviation="3" />
            <feOffset dx="0" dy="2" result="offsetblur" />
            <feComponentTransfer>
                <feFuncA type="linear" slope="0.1" />
            </feComponentTransfer>
            <feMerge>
                <feMergeNode />
                <feMergeNode in="SourceGraphic" />
            </feMerge>
        </filter>
    </defs>

    <rect width="100%" height="100%" fill="{color_bg}" />
    '''

    # Helper to calculate intersection with rectangle for cleaner lines
    def get_rect_intersection(x, y, tx, ty, w, h):
        dx = tx - x
        dy = ty - y
        if dx == 0 and dy == 0: return x, y
        scale = min(abs((w/2)/dx) if dx != 0 else 999, abs((h/2)/dy) if dy != 0 else 999)
        return x + dx * scale, y + dy * scale

    # 1. Draw CONNECTOR LINES first (so they are behind shapes)
    
    # Entity <-> Attribute
    for name, attrs in entities.items():
        ex, ey = positions[name]
        for attr_name, _ in attrs:
            ax, ay = positions[attr_name]
            # Shorten line to touch edges
            ix, iy = get_rect_intersection(ex, ey, ax, ay, entity_w, entity_h)
            svg += f'<line x1="{ix}" y1="{iy}" x2="{ax}" y2="{ay}" stroke="{color_line}" stroke-width="2" />'

    # Entity <-> Relationship
    for rel in relationships:
        rname = rel["name"]
        rx, ry = positions[rname]
        
        for ename in [rel["e1"], rel["e2"]]:
            ex, ey = positions[ename]
            # Connect from edge of entity to edge of relationship diamond
            ix, iy = get_rect_intersection(ex, ey, rx, ry, entity_w, entity_h)
            svg += f'<line x1="{ix}" y1="{iy}" x2="{rx}" y2="{ry}" stroke="{color_line}" stroke-width="2" />'
            
            # Cardinality Labels (1, N)
            card = rel.get("card1", "") if ename == rel["e1"] else rel.get("card2", "")
            if card:
                mx, my = (ix + rx) / 2, (iy + ry) / 2
                svg += f'<text x="{mx}" y="{my-8}" text-anchor="middle" font-size="14" font-weight="600" fill="{color_line}" font-family="Segoe UI, sans-serif">{card}</text>'

    # 2. Draw ATTRIBUTES (Ellipses)
    for name, attrs in entities.items():
        for attr_name, key_type in attrs:
            ax, ay = positions[attr_name]
            underline = "text-decoration: underline;" if key_type == "PK" else ""
            svg += f'''
            <g filter="url(#shadow)">
                <ellipse cx="{ax}" cy="{ay}" rx="{attr_rx}" ry="{attr_ry}" fill="{color_attr_bg}" stroke="{color_line}" stroke-width="2" />
                <text x="{ax}" y="{ay+5}" text-anchor="middle" font-size="14" font-weight="500" fill="{color_text}" style="{underline}" font-family="Segoe UI, sans-serif">{attr_name}</text>
            </g>
            '''

    # 3. Draw RELATIONSHIPS (Diamonds)
    for rel in relationships:
        rname = rel["name"]
        print_name = rel.get("label", rname)
        rx, ry = positions[rname]
        points = f"{rx},{ry-rel_size} {rx+rel_size*1.3},{ry} {rx},{ry+rel_size} {rx-rel_size*1.3},{ry}"
        svg += f'''
        <g filter="url(#shadow)">
            <polygon points="{points}" fill="{color_rel_bg}" stroke="{color_line}" stroke-width="2" />
            <text x="{rx}" y="{ry+5}" text-anchor="middle" font-size="14" font-weight="600" fill="{color_text}" font-family="Segoe UI, sans-serif">{print_name}</text>
        </g>
        '''

    # 4. Draw ENTITIES (Rectangles)
    for name in entities:
        ex, ey = positions[name]
        svg += f'''
        <g filter="url(#shadow)">
            <rect x="{ex-entity_w/2}" y="{ey-entity_h/2}" width="{entity_w}" height="{entity_h}" fill="{color_entity_bg}" stroke="{color_line}" stroke-width="2" />
            <text x="{ex}" y="{ey+6}" text-anchor="middle" font-size="18" font-weight="600" fill="{color_text}" font-family="Segoe UI, sans-serif">{name}</text>
        </g>
        '''

    svg += "</svg>"

    with open(filename, "w", encoding="utf-8") as f:
        f.write(svg)

    webbrowser.open(os.path.abspath(filename))

    