from alembic import op

revision = '001'
down_revision = None


def upgrade():
    op.execute('''CREATE TABLE services (
        id serial PRIMARY KEY, name varchar(80) NOT NULL, price integer NOT NULL,
        duration integer NOT NULL, description varchar(300) NOT NULL)''')
    op.execute('''CREATE TABLE slots (
        id serial PRIMARY KEY, date date NOT NULL, time time NOT NULL,
        busy boolean NOT NULL DEFAULT false, blocked boolean NOT NULL DEFAULT false,
        booking_id integer, UNIQUE(date, time), CHECK (busy = (booking_id IS NOT NULL)),
        CHECK (NOT (busy AND blocked)))''')
    op.execute('''CREATE TABLE bookings (
        id serial PRIMARY KEY, name varchar(80) NOT NULL, phone varchar(16) NOT NULL,
        service_id integer NOT NULL REFERENCES services, slot_id integer NOT NULL REFERENCES slots,
        service varchar(80) NOT NULL, price integer NOT NULL, duration integer NOT NULL,
        cancelled boolean NOT NULL DEFAULT false)''')
    op.create_foreign_key('slot_booking', 'slots', 'bookings', ['booking_id'], ['id'])
    op.create_index('ix_slots_booking_id', 'slots', ['booking_id'])
    op.execute("""INSERT INTO services (name,price,duration,description) VALUES
        ('Мужская стрижка', 1800, 60, 'Подбор формы, мытьё головы, стрижка и укладка.'),
        ('Оформление бороды', 1200, 30, 'Коррекция длины, чёткие контуры и уход с маслом.'),
        ('Стрижка + борода', 2600, 90, 'Мужская стрижка, укладка и полное оформление бороды.')""")


def downgrade():
    op.drop_constraint('slot_booking', 'slots')
    for table in ('bookings', 'slots', 'services'):
        op.drop_table(table)
