from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError
from django.db.models import Q
from django.utils import timezone

from desktop_django_starter.activity import served_active_tasks

ABANDONED = "Abandoned - app restarted"


class Command(BaseCommand):
    help = "Recover tasks interrupted by the last quit, after an owned desktop profile restart."

    def handle(self, *args: object, **options: object) -> None:
        try:
            if apps.is_installed("django_tasks_db"):
                self._fail_interrupted_tasks()
            if apps.is_installed("tasks_demo"):
                self._fail_interrupted_routines()
        except DatabaseError as error:
            raise CommandError(
                "Routine startup recovery failed: the routine database could not be updated."
            ) from error

    def _fail_interrupted_tasks(self) -> None:
        # The previous worker has stopped, so an entry that still claims to run
        # never finishes and would prompt on every quit. Queued entries stay.
        from django.tasks import TaskResultStatus

        for task in served_active_tasks().filter(status=TaskResultStatus.RUNNING):
            task.set_failed(RuntimeError(ABANDONED))

    def _fail_interrupted_routines(self) -> None:
        from tasks_demo.models import SimulatedTask

        # Queued routines run with their queue entry on this start. One without
        # a backend ID never entered the queue.
        SimulatedTask.objects.filter(
            Q(status=SimulatedTask.Status.RUNNING)
            | Q(status=SimulatedTask.Status.PENDING, backend_task_id="")
        ).update(
            status=SimulatedTask.Status.FAILED,
            result=ABANDONED,
            completed_at=timezone.now(),
        )
