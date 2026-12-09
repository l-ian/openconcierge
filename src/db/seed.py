try:
    from src.db.database import get_connection, init_db
except ImportError:
    from database import get_connection, init_db


ROOM_CATEGORIES = [
    (
        "Classic Room Queen Bed",
        2,
        380.0,
        "Camera intima e confortevole con affaccio sui cortili interni, ideale per un soggiorno all'insegna della quiete.",
    ),
    (
        "Classic Room King Bed",
        2,
        430.0,
        "Circa 30 mq con letto king size (o due letti singoli su richiesta) e affaccio sui cortili interni.",
    ),
    (
        "Superior Room King Bed",
        2,
        510.0,
        "Ambienti più ampi con letto king size e finestre o balconi affacciati sulle vie del centro o su scorci laterali.",
    ),
    (
        "Deluxe Sea View Room Queen Bed",
        2,
        620.0,
        "Circa 20-25 mq con letto queen size e vista panoramica sul mare.",
    ),
    (
        "Deluxe Sea View Room King Bed",
        2,
        690.0,
        "Circa 30 mq con letto king size (o due letti singoli), bagno con vasca e vista panoramica sul mare.",
    ),
    (
        "Deluxe Sea View Junior Suite",
        3,
        890.0,
        "Circa 45 mq con vista mare, letto king size (o due letti singoli su richiesta) e sala da bagno con vasca idromassaggio.",
    ),
    (
        "Deluxe Sea View Suite",
        2,
        1150.0,
        "Circa 55 mq con doppio affaccio frontale sul mare, salotto separato dalla zona notte e bagno con vasca idromassaggio.",
    ),
    (
        "Luxury Top Class Suite",
        2,
        1850.0,
        "Residenza esclusiva di 110-120 mq con ampio salone separato, balconi vista mare e sala da bagno con vasca idromassaggio.",
    ),
    (
        "Presidential Suite",
        3,
        3500.0,
        "Residenza privata di 300 mq con vista panoramica sul golfo, letto extra king e camera singola aggiuntiva con accesso indipendente.",
    ),
]

ROOMS_BY_CATEGORY = {
    "Classic Room Queen Bed": ["101", "102"],
    "Classic Room King Bed": ["103", "104"],
    "Superior Room King Bed": ["201", "202"],
    "Deluxe Sea View Room Queen Bed": ["301", "302"],
    "Deluxe Sea View Room King Bed": ["303", "304"],
    "Deluxe Sea View Junior Suite": ["401", "402"],
    "Deluxe Sea View Suite": ["501", "502"],
    "Luxury Top Class Suite": ["601"],
    "Presidential Suite": ["701"],
}

EXTRA_SERVICES = [
    (
        "Cena degustazione al Ristorante Panoramico",
        140.0,
        "Menu degustazione sul roof garden con vista panoramica sul mare (bevande escluse).",
    ),
    (
        "Aperitivo sulla Terrazza Lounge",
        45.0,
        "Selezione di cocktail d'autore e finger food serviti al tramonto sulla terrazza panoramica.",
    ),
    (
        "Pranzo o cena al Bistrot Tradizionale",
        75.0,
        "Percorso gastronomico ispirato alla tradizione culinaria locale.",
    ),
    (
        "Massaggio privato in Area Benessere SPA",
        110.0,
        "Trattamento benessere personalizzato di 60 minuti presso la SPA interna dell'hotel.",
    ),
    (
        "Transfer privato con autista",
        85.0,
        "Trasferimento privato da o per l'aeroporto o la stazione ferroviaria centrale.",
    ),
    (
        "Late Check-out",
        90.0,
        "Estensione dell'orario di rilascio camera fino alle 15:00, soggetta a disponibilità.",
    ),
]


def seed_db() -> None:
    """Populate the database with the hotel room and extra service catalog."""
    init_db()
    conn = get_connection()
    cursor = conn.cursor()

    existing = cursor.execute("SELECT COUNT(*) FROM room_category").fetchone()[0]
    if existing > 0:
        print("Database already seeded. Skipping.")
        conn.close()
        return

    category_ids: dict[str, int] = {}
    for name, max_occupancy, base_rate, description in ROOM_CATEGORIES:
        cursor.execute(
            """
            INSERT INTO room_category (name, max_occupancy, base_rate, description)
            VALUES (?, ?, ?, ?)
            """,
            (name, max_occupancy, base_rate, description),
        )
        category_ids[name] = int(cursor.lastrowid)

    rooms_to_insert = [
        (room_number, category_ids[category_name])
        for category_name, room_numbers in ROOMS_BY_CATEGORY.items()
        for room_number in room_numbers
    ]
    cursor.executemany(
        """
        INSERT INTO room (room_number, category_id)
        VALUES (?, ?)
        """,
        rooms_to_insert,
    )

    cursor.executemany(
        """
        INSERT INTO extra_service (name, price, description)
        VALUES (?, ?, ?)
        """,
        EXTRA_SERVICES,
    )

    conn.commit()
    conn.close()
    print(
        f"Database seeded successfully: {len(ROOM_CATEGORIES)} categories, "
        f"{len(rooms_to_insert)} rooms, {len(EXTRA_SERVICES)} extra services."
    )


if __name__ == "__main__":
    seed_db()