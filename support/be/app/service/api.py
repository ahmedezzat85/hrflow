"""What the service module offers to the screens' routes of the other modules."""
from app.service.people import holidays_between
from app.service.forms import SeenVersion, Storable
from app.service.people import may_work_tickets, names_of, ticket_workers
from app.service.saved_by import ChangedByOther, changed_by_other

__all__ = ["ChangedByOther", "SeenVersion", "Storable", "changed_by_other", "holidays_between",
           "may_work_tickets", "names_of", "ticket_workers"]
