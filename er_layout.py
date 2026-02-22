import math

def generate_layout(entities, relationships):
    """
    Generates a layout for Chen's notation.
    Entities are placed in a row.
    Relationships are placed between the entities they connect.
    Attributes are clustered around their respective entities.
    """
    positions = {}
    
    # Constants for layout
    canvas_mid_x = 0
    canvas_mid_y = 0
    entity_spacing = 700
    base_attr_rx = 200
    base_attr_ry = 160
    
    entity_names = list(entities.keys())
    num_entities = len(entity_names)
    
    # 1. Position Entities in a central row
    for i, name in enumerate(entity_names):
        # Center the row of entities
        offset = (i - (num_entities - 1) / 2) * entity_spacing
        ex = canvas_mid_x + offset
        ey = canvas_mid_y
        positions[name] = (ex, ey)
        
        # 2. Position Attributes around each entity
        attrs = entities[name]
        total_attrs = len(attrs)
        for j, (attr_name, _) in enumerate(attrs):
            # Calculate angle (distribute them mostly upwards and outwards)
            # Use a range of angles that spreads them nicely
            angle_step = math.pi / (total_attrs + 1)
            angle = math.pi + (j + 1) * angle_step
            
            # For entities on the left, shift attributes more to the left, and vice versa
            if offset < 0:
                angle += 0.2
            elif offset > 0:
                angle -= 0.2
                
            # Stagger the radii to avoid ellipses colliding if there are many attributes
            stagger_factor = (j % 2) * 0.4
            current_rx = base_attr_rx * (1 + stagger_factor)
            current_ry = base_attr_ry * (1 + stagger_factor)
                
            ax = ex + current_rx * math.cos(angle)
            ay = ey + current_ry * math.sin(angle)
            positions[attr_name] = (ax, ay)

    # 3. Position Relationships between entities
    # Handle multiple relationships between same entities by offsetting them?
    # Right now, assuming max 1 relationship between same two entities
    for rel in relationships:
        e1, e2 = rel["e1"], rel["e2"]
        if e1 in positions and e2 in positions:
            x1, y1 = positions[e1]
            x2, y2 = positions[e2]
            # Center of the two entities
            rx = (x1 + x2) / 2
            ry = (y1 + y2) / 2
            positions[rel["name"]] = (rx, ry)

    return positions

    