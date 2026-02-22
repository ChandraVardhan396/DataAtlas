from er_layout import generate_layout
from er_svg_builder import build_er_svg


def parse_input():
    entities = {}
    relationships = []

    print("\nEnter ER Diagram Data (type 'done' to finish)\n")

    while True:
        user_input = input(">> ").strip()

        if user_input.lower() == "done":
            break

        parts = user_input.split()

        if not parts:
            continue

        # ---------------- ENTITY ----------------
        if parts[0] == "entity":
            if len(parts) < 2:
                print("⚠ Invalid entity format")
                continue

            entities[parts[1]] = []

        # ---------------- ATTRIBUTE ----------------
        elif parts[0] == "attribute":
            if len(parts) < 3:
                print("⚠ Invalid attribute format")
                continue

            entity = parts[1]
            attr = parts[2]
            key = parts[3] if len(parts) > 3 else None

            if entity not in entities:
                print(f"⚠ Entity '{entity}' not defined yet")
                continue

            entities[entity].append((attr, key))

        # ---------------- RELATIONSHIP ----------------
        elif parts[0] == "relationship":

            if len(parts) < 4:
                print("⚠ Invalid relationship format")
                print("Correct format:")
                print("relationship Name Entity1 Entity2 1 N")
                continue

            name = parts[1]
            e1 = parts[2]
            e2 = parts[3]

            # Default cardinality if not provided
            if len(parts) >= 6:
                card1 = parts[4]
                card2 = parts[5]
            else:
                card1 = "1"
                card2 = "N"

            relationships.append({
                "name": name,
                "e1": e1,
                "e2": e2,
                "card1": card1,
                "card2": card2
            })

        else:
            print("⚠ Unknown command")

    return entities, relationships


def main():
    entities, relationships = parse_input()
    positions = generate_layout(entities, relationships)
    build_er_svg(positions, entities, relationships)


if __name__ == "__main__":
    main()
    
