"""The CI check that keeps raw SQL writes, which the audit cannot see, out of the Support service code."""
from tools import check_raw_sql


def test_the_service_code_has_no_raw_sql_writes():
    assert check_raw_sql.check() == []


def test_each_kind_of_raw_sql_write_is_caught():
    for line in ('conn.execute(text("UPDATE contracts.contract SET status = 1"))',
                 's.execute(text("delete from desk.ticket"))',
                 'conn.exec_driver_sql("INSERT INTO clients.client VALUES (1)")',
                 'cur.execute("TRUNCATE desk.ticket")',
                 'conn.execute(text(f"UPDATE {table} SET x = 1"))',
                 'conn.execute(text("MERGE INTO a USING b ON true " + more))',
                 'conn.execute(text("COPY desk.ticket FROM STDIN"))'):
        assert check_raw_sql.check_source(line, "app/x.py"), line


def test_reads_and_session_changes_are_allowed():
    for line in ('conn.execute(text("SELECT version_num FROM service.alembic_version"))',
                 's.execute(select(Ticket))',
                 's.execute(update(Ticket).values(status=1))',  # refused at run time by the audit instead
                 'log.info("updated")'):
        assert check_raw_sql.check_source(line, "app/x.py") == [], line
