import json
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from threading import Event
from unittest import mock
from uuid import UUID

import pytest
from django.core.management import CommandError, call_command
from django.db import (
    OperationalError,
    ProgrammingError,
    close_old_connections,
    connection,
    transaction,
)
from django.db.models import QuerySet
from django.tasks import TaskResultStatus
from django.urls import reverse
from django.utils import timezone
from django_tasks_db.models import DBTaskResult

from tasks_demo.models import SimulatedTask
from tasks_demo.tasks import (
    CLEAR_BATCH_SIZE,
    SimulatedTaskFailure,
    reconcile_task_with_backend,
    run_simulated_task,
)

pytestmark = pytest.mark.django_db


def enqueue_demo_task(task: SimulatedTask) -> DBTaskResult:
    backend_result = run_simulated_task.enqueue(task.pk)
    task.backend_task_id = backend_result.id
    task.save(update_fields=["backend_task_id"])
    return DBTaskResult.objects.get(pk=backend_result.id)


class TestSimulatedTaskModel:
    def test_create_task_with_defaults(self):
        task = SimulatedTask.objects.create(label="Restocking hay loft")

        assert task.pk is not None
        assert task.label == "Restocking hay loft"
        assert task.backend_task_id == ""
        assert task.status == SimulatedTask.Status.PENDING
        assert task.result is None
        assert task.duration is None
        assert task.created_at is not None
        assert task.completed_at is None

    def test_status_choices_are_valid(self):
        choices = {c.value for c in SimulatedTask.Status}
        assert choices == {"PENDING", "RUNNING", "DONE", "FAILED"}

    def test_ordering_is_newest_first(self):
        task_a = SimulatedTask.objects.create(label="First")
        task_b = SimulatedTask.objects.create(label="Second")

        tasks = list(SimulatedTask.objects.all())
        assert tasks[0].pk == task_b.pk
        assert tasks[1].pk == task_a.pk


class TestRunSimulatedTask:
    def test_task_transitions_to_done(self):
        task = SimulatedTask.objects.create(label="Test task")

        with mock.patch("tasks_demo.tasks.time.sleep"):
            with mock.patch("tasks_demo.tasks.random.random", return_value=1.0):
                with mock.patch("tasks_demo.tasks.random.uniform", return_value=4.0):
                    with mock.patch(
                        "tasks_demo.tasks.random.choice",
                        return_value="Routine complete: supplies are counted and stowed.",
                    ):
                        result = run_simulated_task.call(task.pk)

        task.refresh_from_db()
        assert task.status == SimulatedTask.Status.DONE
        assert task.result == "Routine complete: supplies are counted and stowed."
        assert task.duration == 4.0
        assert task.completed_at is not None
        assert result["status"] == SimulatedTask.Status.DONE

    def test_task_transitions_to_failed(self):
        task = SimulatedTask.objects.create(label="Failing task")

        with mock.patch("tasks_demo.tasks.time.sleep"):
            with mock.patch("tasks_demo.tasks.random.random", return_value=0.0):
                with mock.patch("tasks_demo.tasks.random.uniform", return_value=3.0):
                    with mock.patch(
                        "tasks_demo.tasks.random.choice",
                        return_value="Routine failed: the hay cart lost a wheel.",
                    ):
                        with pytest.raises(SimulatedTaskFailure):
                            run_simulated_task.call(task.pk)

        task.refresh_from_db()
        assert task.status == SimulatedTask.Status.FAILED
        assert task.result == "Routine failed: the hay cart lost a wheel."
        assert task.duration == 3.0
        assert task.completed_at is not None

    def test_interleaved_claim_runs_body_once(self, client):
        task = SimulatedTask.objects.create(label="Overlapping task")
        scheduled_task = enqueue_demo_task(task)
        scheduled_task.status = TaskResultStatus.RUNNING
        scheduled_task.save(update_fields=["status"])
        original_update = QuerySet.update
        loser_results = []
        interleaved = False

        def interleave(queryset, **kwargs):
            nonlocal interleaved
            if (
                queryset.model is SimulatedTask
                and kwargs == {"status": "RUNNING"}
                and not interleaved
            ):
                interleaved = True
                loser_results.append(run_simulated_task.call(task.pk))
            return original_update(queryset, **kwargs)

        with (
            mock.patch("django.db.models.QuerySet.update", autospec=True, side_effect=interleave),
            mock.patch("tasks_demo.tasks.time.sleep") as sleep,
            mock.patch("tasks_demo.tasks.random.uniform", return_value=4.0) as uniform,
            mock.patch("tasks_demo.tasks.random.random", return_value=1.0),
            mock.patch("tasks_demo.tasks.random.choice", return_value="Winner result"),
        ):
            result = run_simulated_task.call(task.pk)

        assert interleaved
        sleep.assert_called_once_with(4.0)
        uniform.assert_called_once()
        task.refresh_from_db()
        assert task.status == "DONE"
        assert task.result == "Winner result"
        assert loser_results[0]["status"] == "DONE"
        assert result == loser_results[0]

    def test_duplicate_during_work_preserves_running_row(self, client):
        task = SimulatedTask.objects.create(label="Winner still working")
        enqueue_demo_task(task)
        duplicates = []

        def during_work(duration):
            # READY queue state must not let polling reset the worker's claim.
            assert (
                client.get(reverse("tasks_demo:task-status")).json()["tasks"][0]["status"]
                == "RUNNING"
            )
            duplicates.append(run_simulated_task.call(task.pk))
            task.refresh_from_db()
            assert task.status == "RUNNING"
            assert task.completed_at is None

        with (
            mock.patch("tasks_demo.tasks.time.sleep", side_effect=during_work) as sleep,
            mock.patch("tasks_demo.tasks.random.uniform", return_value=4.0),
            mock.patch("tasks_demo.tasks.random.random", return_value=1.0),
            mock.patch("tasks_demo.tasks.random.choice", return_value="Winner finished"),
        ):
            result = run_simulated_task.call(task.pk)
        sleep.assert_called_once_with(4.0)
        assert duplicates[0]["status"] == "RUNNING"
        task.refresh_from_db()
        assert task.status == "DONE"
        assert task.result == result["result"] == "Winner finished"

    def test_running_duplicate_does_not_finalize_winner(self, client):
        task = SimulatedTask.objects.create(label="Running duplicate")
        scheduled_task = enqueue_demo_task(task)
        task.status = SimulatedTask.Status.RUNNING
        task.save(update_fields=["status"])
        with mock.patch("tasks_demo.tasks.time.sleep") as sleep:
            payload = run_simulated_task.call(task.pk)
        sleep.assert_not_called()
        assert payload["status"] == "RUNNING"
        assert payload["completed_at"] is None
        scheduled_task.status = TaskResultStatus.SUCCESSFUL
        scheduled_task.return_value = payload
        scheduled_task.save(update_fields=["status", "return_value"])
        response = client.get(reverse("tasks_demo:task-status"))
        task.refresh_from_db()
        assert response.json()["tasks"][0]["status"] == "RUNNING"
        assert task.completed_at is None

    def test_ready_backend_does_not_reset_claim(self, client):
        task = SimulatedTask.objects.create(label="Claimed task")
        enqueue_demo_task(task)
        task.status = SimulatedTask.Status.RUNNING
        task.save(update_fields=["status"])
        client.get(reverse("tasks_demo:task-status"))
        task.refresh_from_db()
        assert task.status == "RUNNING"

    def test_terminal_tasks_are_left_unchanged(self):
        completed_at = timezone.now()
        task = SimulatedTask.objects.create(
            label="Already failed",
            status=SimulatedTask.Status.FAILED,
            result="Abandoned - app restarted",
            duration=2.0,
            completed_at=completed_at,
        )

        with mock.patch("tasks_demo.tasks.time.sleep") as sleep:
            result = run_simulated_task.call(task.pk)

        task.refresh_from_db()
        sleep.assert_not_called()
        assert task.status == SimulatedTask.Status.FAILED
        assert result == {
            "status": SimulatedTask.Status.FAILED,
            "result": "Abandoned - app restarted",
            "duration": 2.0,
            "completed_at": completed_at.isoformat(),
        }


class TestTaskViews:
    def test_task_list_page_renders(self, client):
        response = client.get(reverse("tasks_demo:task-list"))

        assert response.status_code == 200
        assert "Start Routine" in response.content.decode()

    def test_task_list_empty_state(self, client):
        response = client.get(reverse("tasks_demo:task-list"))

        assert "No routines underway" in response.content.decode()

    def test_task_status_empty(self, client):
        response = client.get(reverse("tasks_demo:task-status"))

        assert response.status_code == 200
        data = json.loads(response.content)
        assert data == {"tasks": []}

    def test_task_create_returns_201_and_enqueues_backend_task(self, client):
        with mock.patch("tasks_demo.views.random.choice", return_value="Restocking hay loft"):
            response = client.post(reverse("tasks_demo:task-run"))

        assert response.status_code == 201
        data = json.loads(response.content)
        task = SimulatedTask.objects.get(pk=data["id"])
        scheduled_task = DBTaskResult.objects.get(pk=task.backend_task_id)

        assert data == {"id": task.pk, "label": "Restocking hay loft", "status": "PENDING"}
        assert task.backend_task_id
        assert UUID(task.backend_task_id)
        assert scheduled_task.status == TaskResultStatus.READY

    def test_enqueue_failure_rolls_back_and_returns_controlled_error(self, client):
        with mock.patch.object(
            type(run_simulated_task), "enqueue", side_effect=RuntimeError("offline")
        ):
            response = client.post(reverse("tasks_demo:task-run"))
        assert response.status_code == 503
        assert response.json() == {"error": "Routine could not be queued. Please try again."}
        assert not SimulatedTask.objects.exists()
        assert not DBTaskResult.objects.exists()
        assert client.get(reverse("tasks_demo:task-status")).json() == {"tasks": []}

    @pytest.mark.parametrize(
        "diagnostics_error",
        [None, OSError("diagnostics unavailable")],
        ids=["logging", "broken-logging"],
    )
    def test_enqueue_signal_failure_rolls_back_queue_and_demo(self, client, diagnostics_error):
        from django.tasks.signals import task_enqueued

        def fail_after_insert(sender, **kwargs):
            assert DBTaskResult.objects.count() == 1
            raise RuntimeError("notification failed")

        task_enqueued.connect(fail_after_insert)
        try:
            with mock.patch(
                "tasks_demo.views.logger.exception", side_effect=diagnostics_error
            ) as log:
                response = client.post(reverse("tasks_demo:task-run"))
            log.assert_called_once_with("Could not queue demo routine")
        finally:
            task_enqueued.disconnect(fail_after_insert)
        assert response.status_code == 503
        assert response.json() == {"error": "Routine could not be queued. Please try again."}
        assert not DBTaskResult.objects.exists()
        assert not SimulatedTask.objects.exists()
        retry = client.post(reverse("tasks_demo:task-run"))
        assert retry.status_code == 201
        task = SimulatedTask.objects.get(pk=retry.json()["id"])
        assert DBTaskResult.objects.filter(pk=task.backend_task_id).exists()
        with (
            mock.patch("tasks_demo.tasks.time.sleep"),
            mock.patch("tasks_demo.tasks.random.random", return_value=1.0),
        ):
            run_simulated_task.call(task.pk)
        task.refresh_from_db()
        assert task.status == "DONE"

    def test_task_create_only_accepts_post(self, client):
        response = client.get(reverse("tasks_demo:task-run"))

        assert response.status_code == 405

    def test_task_status_returns_created_tasks(self, client):
        SimulatedTask.objects.create(
            label="Done task",
            backend_task_id="done-task-id",
            status=SimulatedTask.Status.DONE,
            result="All good",
            duration=5.2,
            completed_at=timezone.now(),
        )

        response = client.get(reverse("tasks_demo:task-status"))

        data = json.loads(response.content)
        assert len(data["tasks"]) == 1
        task_data = data["tasks"][0]
        assert task_data["label"] == "Done task"
        assert task_data["status"] == "DONE"
        assert task_data["result"] == "All good"
        assert task_data["duration"] == 5.2
        assert task_data["created_at"] is not None
        assert task_data["completed_at"] is not None

    def test_task_status_does_not_claim_before_worker(self, client):
        task = SimulatedTask.objects.create(label="Queued task")
        scheduled_task = enqueue_demo_task(task)
        scheduled_task.status = TaskResultStatus.RUNNING
        scheduled_task.started_at = timezone.now()
        scheduled_task.save(update_fields=["status", "started_at"])

        response = client.get(reverse("tasks_demo:task-status"))

        task.refresh_from_db()
        data = json.loads(response.content)
        assert response.status_code == 200
        assert task.status == SimulatedTask.Status.PENDING
        assert data["tasks"][0]["status"] == "PENDING"

    def test_task_status_recovers_successful_backend_result(self, client):
        task = SimulatedTask.objects.create(
            label="Recoverable task",
            status=SimulatedTask.Status.RUNNING,
        )
        scheduled_task = enqueue_demo_task(task)
        completed_at = timezone.now()
        scheduled_task.status = TaskResultStatus.SUCCESSFUL
        scheduled_task.return_value = {
            "status": SimulatedTask.Status.DONE,
            "result": "Routine complete: every stall passed inspection.",
            "duration": 4.2,
            "completed_at": completed_at.isoformat(),
        }
        scheduled_task.finished_at = completed_at
        scheduled_task.save(update_fields=["status", "return_value", "finished_at"])

        response = client.get(reverse("tasks_demo:task-status"))

        task.refresh_from_db()
        data = json.loads(response.content)
        assert response.status_code == 200
        assert task.status == SimulatedTask.Status.DONE
        assert task.result == "Routine complete: every stall passed inspection."
        assert task.duration == 4.2
        assert task.completed_at == completed_at
        assert data["tasks"][0]["status"] == "DONE"

    @pytest.mark.parametrize("loader", ["poll", "single"])
    @pytest.mark.parametrize("status", [SimulatedTask.Status.PENDING, SimulatedTask.Status.RUNNING])
    def test_reconciliation_rejects_another_routines_completion(self, client, loader, status):
        owner = SimulatedTask.objects.create(label="Owner")
        backend = enqueue_demo_task(owner)
        backend.started_at = timezone.now()
        backend.save(update_fields=["started_at"])
        backend.set_successful(
            {
                "status": SimulatedTask.Status.DONE,
                "result": "Owner's completion",
                "duration": 2.0,
                "completed_at": timezone.now().isoformat(),
            }
        )
        other = SimulatedTask.objects.create(
            label="Stale reference", status=status, backend_task_id=str(backend.pk)
        )

        if loader == "poll":
            rows = client.get(reverse("tasks_demo:task-status")).json()["tasks"]
            assert {row["id"]: row["result"] for row in rows}[owner.pk] == "Owner's completion"
            assert {row["id"]: row["started_at"] for row in rows}[other.pk] is None
        else:
            reconcile_task_with_backend(other)

        other.refresh_from_db()
        if status == SimulatedTask.Status.PENDING:
            assert other.status == SimulatedTask.Status.FAILED
            assert other.result == "Task result could not be found."
        else:
            assert other.status == SimulatedTask.Status.RUNNING
            assert other.result is None
            assert other.completed_at is None

    def test_task_status_reports_when_a_running_routine_started(self, client):
        started = timezone.now()
        running = SimulatedTask.objects.create(label="Running", status="RUNNING")
        backend = enqueue_demo_task(running)
        backend.status = TaskResultStatus.RUNNING
        backend.started_at = started
        backend.save(update_fields=["status", "started_at"])
        SimulatedTask.objects.filter(pk=running.pk).update(created_at=started - timedelta(hours=9))
        queued = SimulatedTask.objects.create(label="Queued")
        enqueue_demo_task(queued)

        rows = client.get(reverse("tasks_demo:task-status")).json()["tasks"]

        assert {row["id"]: row["started_at"] for row in rows} == {
            running.pk: started.isoformat(),
            queued.pk: None,
        }

    def test_task_status_marks_missing_backend_results_failed(self, client):
        task = SimulatedTask.objects.create(
            label="Missing backend task",
            backend_task_id="00000000-0000-0000-0000-000000000000",
        )

        response = client.get(reverse("tasks_demo:task-status"))

        task.refresh_from_db()
        data = json.loads(response.content)
        assert response.status_code == 200
        assert task.status == SimulatedTask.Status.FAILED
        assert task.result == "Task result could not be found."
        assert task.completed_at is not None
        assert data["tasks"][0]["status"] == "FAILED"

    def test_task_status_handles_empty_backend_tracebacks(self, client):
        task = SimulatedTask.objects.create(
            label="Broken backend task",
            status=SimulatedTask.Status.RUNNING,
        )
        scheduled_task = enqueue_demo_task(task)
        task.backend_task_id = str(scheduled_task.pk)
        task.save(update_fields=["backend_task_id"])
        scheduled_task.status = TaskResultStatus.FAILED
        scheduled_task.exception_class_path = "builtins.RuntimeError"
        scheduled_task.traceback = ""
        scheduled_task.finished_at = timezone.now()
        scheduled_task.save(
            update_fields=["status", "exception_class_path", "traceback", "finished_at"]
        )

        response = client.get(reverse("tasks_demo:task-status"))

        task.refresh_from_db()
        data = json.loads(response.content)
        assert response.status_code == 200
        assert task.status == SimulatedTask.Status.FAILED
        assert task.result == "Task exited before the demo row was finalized."
        assert data["tasks"][0]["status"] == "FAILED"

    def test_task_status_only_accepts_get(self, client):
        response = client.post(reverse("tasks_demo:task-status"))

        assert response.status_code == 405

    def test_task_list_sets_csrf_cookie(self, client):
        response = client.get(reverse("tasks_demo:task-list"))

        assert "csrftoken" in response.cookies


class TestTaskClear:
    def test_clear_uses_normalized_reference_index_across_batches(self, client):
        earlier = SimulatedTask.objects.create(label="Earlier legacy reference", status="FAILED")
        SimulatedTask.objects.bulk_create(
            SimulatedTask(label="History", status="DONE", backend_task_id=UUID(int=i).hex)
            for i in range(1, 3 * CLEAR_BATCH_SIZE + 1)
        )
        owner = SimulatedTask.objects.create(label="Shared result owner", status="DONE")
        shared = enqueue_demo_task(owner)
        shared.set_successful("Synthetic result")
        earlier.backend_task_id = f"urn:uuid:{{{str(shared.pk).upper()}}}"
        earlier.save(update_fields=["backend_task_id"])
        exclusive = SimulatedTask.objects.create(label="Exclusive result owner", status="DONE")
        retired = enqueue_demo_task(exclusive)
        retired.set_successful("Synthetic result")
        lookups = []

        def record_reference_lookup(execute, sql, params, many, context):
            if 'AS "result_hex"' in sql:
                lookups.append((sql, params))
            return execute(sql, params, many, context)

        with connection.execute_wrapper(record_reference_lookup):
            assert client.post(reverse("tasks_demo:task-clear")).status_code == 200

        assert not SimulatedTask.objects.exists()
        assert list(DBTaskResult.objects.values_list("pk", flat=True)) == [shared.pk]
        assert len(lookups) == 4
        with connection.cursor() as cursor:
            for sql, params in lookups:
                cursor.execute("EXPLAIN QUERY PLAN " + sql, params)
                assert any(
                    "SEARCH" in detail and "routine_backend_ref_hex_idx" in detail
                    for _, _, _, detail in cursor.fetchall()
                )

    def test_clear_preserves_active_rows_and_queue(self, client):
        queued = SimulatedTask.objects.create(label="Queued")
        queued_backend = enqueue_demo_task(queued)
        running = SimulatedTask.objects.create(label="Running", status="RUNNING")
        running_backend = enqueue_demo_task(running)
        for status in ("DONE", "FAILED"):
            SimulatedTask.objects.create(label=status, status=status)

        response = client.post(reverse("tasks_demo:task-clear"))

        assert response.status_code == 200
        assert response.json() == {"cleared": True}
        assert set(SimulatedTask.objects.values_list("pk", flat=True)) == {queued.pk, running.pk}
        assert set(DBTaskResult.objects.values_list("pk", flat=True)) == {
            queued_backend.pk,
            running_backend.pk,
        }
        with (
            mock.patch("tasks_demo.tasks.time.sleep"),
            mock.patch("tasks_demo.tasks.random.random", return_value=1.0),
        ):
            result = run_simulated_task.call(queued.pk)
        queued.refresh_from_db()
        assert queued.status == result["status"] == "DONE"

    def test_clear_retires_only_owned_terminal_backend_results(self, client):
        def routine(backend_status, **metadata):
            task = SimulatedTask.objects.create(label="Finished", status="DONE")
            backend = enqueue_demo_task(task)
            DBTaskResult.objects.filter(pk=backend.pk).update(status=backend_status, **metadata)
            return task, backend.pk

        _, success_id = routine(TaskResultStatus.SUCCESSFUL, return_value="Synthetic payload")
        failed, failed_id = routine(TaskResultStatus.FAILED, traceback="Synthetic diagnostic")
        SimulatedTask.objects.filter(pk=failed.pk).update(
            status="FAILED", backend_task_id=failed_id.hex
        )
        _, ready_id = routine(TaskResultStatus.READY)
        _, running_id = routine(TaskResultStatus.RUNNING)
        _, foreign_id = routine(TaskResultStatus.SUCCESSFUL, task_path="retired.tasks.other_task")
        _, malformed_id = routine(TaskResultStatus.SUCCESSFUL, args_kwargs={"args": []})
        stale, stale_id = routine(TaskResultStatus.SUCCESSFUL)
        DBTaskResult.objects.filter(pk=stale_id).update(
            args_kwargs={"args": [stale.pk + 1], "kwargs": {}}
        )
        active = SimulatedTask.objects.create(label="Active", status="RUNNING")
        active_backend = enqueue_demo_task(active)
        active_backend.claim("synthetic-worker")
        _, shared_id = routine(TaskResultStatus.SUCCESSFUL)
        active_alias = SimulatedTask.objects.create(
            label="Legacy shared reference", backend_task_id=shared_id.hex.upper()
        )
        unrelated = run_simulated_task.enqueue(100_000)
        DBTaskResult.objects.filter(pk=unrelated.id).update(status=TaskResultStatus.SUCCESSFUL)
        SimulatedTask.objects.create(
            label="Legacy history", status="FAILED", backend_task_id="bad-id"
        )

        response = client.post(reverse("tasks_demo:task-clear"))

        assert response.status_code == 200
        assert response.json() == {"cleared": True}
        assert set(SimulatedTask.objects.values_list("pk", flat=True)) == {
            active.pk,
            active_alias.pk,
        }
        assert not DBTaskResult.objects.filter(pk__in=[success_id, failed_id]).exists()
        assert set(DBTaskResult.objects.values_list("pk", flat=True)) == {
            ready_id,
            running_id,
            foreign_id,
            malformed_id,
            stale_id,
            active_backend.pk,
            shared_id,
            UUID(unrelated.id),
        }

    def test_clear_retains_a_shared_result_when_its_earlier_reference_is_cleared(self, client):
        stale = SimulatedTask.objects.create(label="Earlier reference", status="FAILED")
        owner = SimulatedTask.objects.create(label="Owner", status="DONE")
        backend = enqueue_demo_task(owner)
        backend.set_successful("Synthetic result")
        SimulatedTask.objects.filter(pk=stale.pk).update(backend_task_id=str(backend.pk))

        with mock.patch("tasks_demo.tasks.CLEAR_BATCH_SIZE", 1):
            response = client.post(reverse("tasks_demo:task-clear"))

        assert response.status_code == 200
        assert not SimulatedTask.objects.exists()
        assert DBTaskResult.objects.filter(pk=backend.pk).exists()

    @pytest.mark.django_db(transaction=True)
    @pytest.mark.parametrize("completion_offset", [timedelta(0), -timedelta(minutes=1)])
    def test_clear_preserves_completion_between_batches(self, client, completion_offset):
        # A negative offset models a worker that computed its completion time
        # before the clear started but committed it between batches.
        finished = SimulatedTask.objects.create(
            label="Earlier completion", status="DONE", completed_at=timezone.now()
        )
        running = SimulatedTask.objects.create(label="Still running", status="RUNNING")
        backend = enqueue_demo_task(running)
        backend.claim("synthetic-worker")
        delete = QuerySet.delete

        def finish_routine():
            assert not SimulatedTask.objects.filter(pk=finished.pk).exists()
            SimulatedTask.objects.filter(pk=running.pk).update(
                status="DONE", completed_at=timezone.now() + completion_offset
            )
            backend.set_successful("Synthetic result")

        def complete_after_first_batch(queryset):
            if queryset.model is SimulatedTask and queryset.filter(pk=finished.pk).exists():
                transaction.on_commit(finish_routine)
            return delete(queryset)

        url = reverse("tasks_demo:task-clear")
        with (
            mock.patch("tasks_demo.tasks.CLEAR_BATCH_SIZE", 1),
            mock.patch.object(QuerySet, "delete", complete_after_first_batch),
        ):
            assert client.post(url).status_code == 200

        assert list(SimulatedTask.objects.values_list("pk", "status")) == [(running.pk, "DONE")]
        assert DBTaskResult.objects.filter(
            pk=backend.pk, status=TaskResultStatus.SUCCESSFUL
        ).exists()

        assert client.post(url).status_code == 200
        assert not SimulatedTask.objects.exists()
        assert not DBTaskResult.objects.filter(pk=backend.pk).exists()

    def test_clear_rolls_back_backend_deletion_if_history_deletion_fails(self, client):
        task = SimulatedTask.objects.create(label="Finished", status="DONE")
        backend = enqueue_demo_task(task)
        backend.set_successful("Synthetic result")
        delete = QuerySet.delete

        def fail_history_deletion(queryset):
            if queryset.model is SimulatedTask:
                assert not DBTaskResult.objects.filter(pk=backend.pk).exists()
                raise RuntimeError("History deletion failed")
            return delete(queryset)

        url = reverse("tasks_demo:task-clear")
        with mock.patch.object(QuerySet, "delete", fail_history_deletion):
            with pytest.raises(RuntimeError, match="History deletion failed"):
                client.post(url)

        assert SimulatedTask.objects.filter(pk=task.pk).exists()
        assert DBTaskResult.objects.filter(pk=backend.pk).exists()
        assert client.post(url).status_code == 200
        assert not SimulatedTask.objects.filter(pk=task.pk).exists()
        assert not DBTaskResult.objects.filter(pk=backend.pk).exists()

    @pytest.mark.django_db(transaction=True)
    @pytest.mark.parametrize("failed", [False, True])
    def test_clear_during_execution_preserves_worker_row(self, client, failed):
        task = SimulatedTask.objects.create(label="Working")
        backend = enqueue_demo_task(task)
        history = SimulatedTask.objects.create(label="History", status="DONE")
        sleeping = Event()
        resume = Event()

        def pause_at_sleep(duration):
            sleeping.set()
            assert resume.wait(timeout=10), "Worker was not resumed"

        def execute():
            close_old_connections()
            try:
                return run_simulated_task.call(task.pk)
            finally:
                close_old_connections()

        with (
            mock.patch("tasks_demo.tasks.time.sleep", side_effect=pause_at_sleep),
            mock.patch("tasks_demo.tasks.random.random", return_value=0.0 if failed else 1.0),
            ThreadPoolExecutor(max_workers=1) as executor,
        ):
            future = executor.submit(execute)
            try:
                assert sleeping.wait(timeout=10), "Worker did not reach sleep"
                task.refresh_from_db()
                assert task.status == "RUNNING"
                assert client.post(reverse("tasks_demo:task-clear")).status_code == 200
                assert not SimulatedTask.objects.filter(pk=history.pk).exists()
                task.refresh_from_db()
                assert task.status == "RUNNING"
                assert DBTaskResult.objects.filter(pk=backend.pk).exists()
            finally:
                resume.set()
            if failed:
                with pytest.raises(SimulatedTaskFailure):
                    future.result(timeout=10)
            else:
                assert future.result(timeout=10)["status"] == "DONE"
        task.refresh_from_db()
        assert task.status == ("FAILED" if failed else "DONE")
        assert task.completed_at is not None
        assert task.result

    @pytest.mark.parametrize("overlapping_poll", [False, True])
    def test_clear_ui_refreshes_active_rows_and_keeps_polling(self, client, overlapping_poll):
        page = client.get(reverse("tasks_demo:task-list")).content.decode()
        assert "Clear Finished Routines" in page
        assert "Queued and running routines keep working." in page
        script = next(
            block.split("</script>")[0]
            for block in page.split("<script>")[1:]
            if "const STATUS_URL" in block
        )
        harness = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const listeners = {};
const container = {innerHTML: ''};
const calls = [];
let scheduled = 0;
let staleResponse;
let cancelled = 0;
const context = {
    console,
    document: {
        cookie: 'csrftoken=test',
        getElementById(id) {
            if (id === 'task-list') return container;
            if (id === 'empty-state-template') return {innerHTML: 'Empty'};
            return {addEventListener(event, callback) {listeners[id] = callback;}};
        },
        querySelectorAll(selector) {
            return OVERLAP && selector.includes('data-status=') ? [{}] : [];
        },
        createElement() {
            return {set textContent(value) {this.innerHTML = value;}};
        },
    },
    setTimeout() {scheduled++; return 1;},
    clearTimeout() {cancelled++;},
    setInterval() {},
    fetch(url, options) {
        calls.push({url, options});
        if (OVERLAP && calls.length === 1) {
            return new Promise(resolve => {staleResponse = resolve;});
        }
        return Promise.resolve({ok: true, json() {
            return Promise.resolve({tasks: [{
                id: 42, label: 'Still queued', status: 'PENDING',
                created_at: new Date().toISOString(),
            }, {
                id: 43, label: 'Waited an hour', status: 'RUNNING',
                created_at: new Date(Date.now() - 3600000).toISOString(),
                started_at: new Date(Date.now() - 5000).toISOString(),
            }, {
                id: 44, label: 'Start unknown', status: 'RUNNING',
                created_at: new Date(Date.now() - 3600000).toISOString(),
                started_at: null,
            }]});
        }});
    },
};
vm.runInNewContext(SCRIPT, context);
listeners['clear-tasks-btn']();
setImmediate(() => {
    const clearIndex = OVERLAP ? 1 : 0;
    assert.equal(calls.length, clearIndex + 2);
    assert.equal(calls[clearIndex].options.method, 'POST');
    assert.equal(calls[clearIndex].options.headers['X-CSRFToken'], 'test');
    assert.equal(calls[clearIndex + 1].url, STATUS_URL);
    assert.equal(cancelled, 1);
    assert.match(container.innerHTML, /Still queued/);
    assert.match(container.innerHTML, /data-status="PENDING"/);
    assert.match(container.innerHTML, /Waited an hour<\/div><div class="task-meta">[56]s</);
    assert.match(container.innerHTML, /Start unknown<\/div><div class="task-meta">\u2026</);
    assert.equal(scheduled, 1);
    assert.ok(listeners['clear-tasks-btn']);
    if (OVERLAP) {
        staleResponse({json() {return Promise.resolve({tasks: []});}});
        setImmediate(() => {
            assert.match(container.innerHTML, /Still queued/);
            assert.equal(scheduled, 1);
        });
    }
});
"""
        result = subprocess.run(
            [
                "node",
                "-e",
                "const SCRIPT = "
                + json.dumps(script)
                + "; const STATUS_URL = "
                + json.dumps(reverse("tasks_demo:task-status"))
                + "; const OVERLAP = "
                + json.dumps(overlapping_poll)
                + ";"
                + harness,
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert result.returncode == 0, result.stderr

    def test_clear_only_accepts_post(self, client):
        assert client.get(reverse("tasks_demo:task-clear")).status_code == 405


def test_only_owned_restart_reconciles_active_routines(tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "desktop_django_starter.settings.packaged",
        "DESKTOP_DJANGO_APP_DATA_DIR": str(tmp_path),
        "DESKTOP_DJANGO_APP_VERSION": "1.0.0",
    }

    def run_manage(*args):
        return subprocess.run(
            [sys.executable, str(root / "manage.py"), *args],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def manage(*args):
        result = run_manage(*args)
        assert result.returncode == 0, result.stderr

    manage("migrate", "--noinput", "--verbosity", "0")
    manage(
        "shell",
        "--verbosity",
        "0",
        "-c",
        "from tasks_demo.models import SimulatedTask; "
        "from tasks_demo.tasks import run_simulated_task; "
        "task = SimulatedTask.objects.create(label='Synthetic pending'); "
        "task.backend_task_id = run_simulated_task.enqueue(task.pk).id; "
        "task.save(update_fields=['backend_task_id']); "
        "SimulatedTask.objects.create(label='Synthetic running', status='RUNNING')",
    )
    manage("check")
    with sqlite3.connect(tmp_path / "state" / "1.0.0" / "app.sqlite3") as connection:
        query = "SELECT status, completed_at FROM tasks_demo_simulatedtask ORDER BY id"
        assert connection.execute(query).fetchall() == [("PENDING", None), ("RUNNING", None)]

        connection.execute(
            "ALTER TABLE tasks_demo_simulatedtask RENAME COLUMN result TO unavailable_result"
        )
        failure = run_manage("recover_stale_routines")
        assert failure.returncode == 1
        assert failure.stderr.strip() == (
            "CommandError: Routine startup recovery failed: the routine database "
            "could not be updated."
        )
        assert connection.execute(query).fetchall() == [("PENDING", None), ("RUNNING", None)]

        connection.execute(
            "ALTER TABLE tasks_demo_simulatedtask RENAME COLUMN unavailable_result TO result"
        )
        manage("recover_stale_routines")
        pending, running = connection.execute(query).fetchall()
        assert pending == ("PENDING", None)
        assert running[0] == "FAILED" and running[1]


class TestStartupReconciliation:
    @pytest.mark.parametrize("error_type", [OperationalError, ProgrammingError])
    def test_database_failures_raise_a_fixed_command_error(self, error_type):
        with mock.patch.object(QuerySet, "update", side_effect=error_type("synthetic detail")):
            with pytest.raises(CommandError) as exc:
                call_command("recover_stale_routines")

        assert str(exc.value) == (
            "Routine startup recovery failed: the routine database could not be updated."
        )
        assert isinstance(exc.value.__cause__, error_type)

    def test_no_demo_app_is_a_noop(self):
        with (
            mock.patch("django.apps.apps.is_installed", return_value=False) as is_installed,
            mock.patch.object(QuerySet, "update") as update,
        ):
            call_command("recover_stale_routines")

        assert is_installed.call_args_list == [
            mock.call("django_tasks_db"),
            mock.call("tasks_demo"),
        ]
        update.assert_not_called()

    def test_queued_routine_runs_after_restart(self):
        task = SimulatedTask.objects.create(label="Queued")
        backend = enqueue_demo_task(task)

        call_command("recover_stale_routines")

        task.refresh_from_db()
        backend.refresh_from_db()
        assert task.status == SimulatedTask.Status.PENDING
        assert backend.status == TaskResultStatus.READY
        with (
            mock.patch("tasks_demo.tasks.time.sleep"),
            mock.patch("tasks_demo.tasks.random.random", return_value=1.0),
        ):
            call_command("db_worker", batch=True, interval=0, verbosity=0, reload=False)
        task.refresh_from_db()
        assert task.status == SimulatedTask.Status.DONE

    def test_interrupted_routine_and_its_queue_entry_fail(self, client):
        task = SimulatedTask.objects.create(label="Interrupted")
        backend = enqueue_demo_task(task)
        backend.claim("previous-worker")
        SimulatedTask.objects.filter(pk=task.pk).update(status=SimulatedTask.Status.RUNNING)

        call_command("recover_stale_routines")

        task.refresh_from_db()
        backend.refresh_from_db()
        assert task.status == SimulatedTask.Status.FAILED
        assert backend.status == TaskResultStatus.FAILED
        assert backend.finished_at is not None
        assert client.get("/desktop/activity/").json() == {"running_tasks": 0, "queued_tasks": 0}

    def test_pending_routine_that_never_entered_the_queue_fails(self):
        task = SimulatedTask.objects.create(label="Never queued")

        call_command("recover_stale_routines")

        task.refresh_from_db()
        assert task.status == SimulatedTask.Status.FAILED
        assert task.result == "Abandoned - app restarted"
        assert task.completed_at is not None

    def test_stale_running_tasks_marked_failed(self):
        task = SimulatedTask.objects.create(
            label="Stale running",
            backend_task_id="stale-running",
            status=SimulatedTask.Status.RUNNING,
        )

        call_command("recover_stale_routines")

        task.refresh_from_db()
        assert task.status == SimulatedTask.Status.FAILED
        assert task.result == "Abandoned - app restarted"
        assert task.completed_at is not None

    def test_completed_tasks_not_affected(self):
        completed_at = timezone.now() - timedelta(minutes=1)
        task = SimulatedTask.objects.create(
            label="Done task",
            backend_task_id="done-task",
            status=SimulatedTask.Status.DONE,
            result="All good",
            completed_at=completed_at,
        )

        call_command("recover_stale_routines")

        task.refresh_from_db()
        assert task.status == SimulatedTask.Status.DONE
        assert task.result == "All good"
        assert task.completed_at == completed_at


@pytest.mark.parametrize("worker_status", [SimulatedTask.Status.DONE, SimulatedTask.Status.FAILED])
@pytest.mark.parametrize("backend_outcome", ["missing", "failed", "successful", "unexpected"])
def test_reconciliation_preserves_worker_finalized_row(worker_status, backend_outcome):
    from types import SimpleNamespace

    from django.tasks.exceptions import TaskResultDoesNotExist

    from tasks_demo.tasks import reconcile_task_with_backend

    task = SimulatedTask.objects.create(
        label="Concurrent completion",
        backend_task_id="backend-id",
        status=SimulatedTask.Status.RUNNING,
    )
    stale = SimulatedTask.objects.get(pk=task.pk)
    completed_at = timezone.now() - timedelta(seconds=1)
    worker_values = {
        "status": worker_status,
        "result": "Exact worker result",
        "duration": 7.25,
        "completed_at": completed_at,
    }

    def lookup(backend_id):
        assert backend_id == task.backend_task_id
        SimulatedTask.objects.filter(pk=task.pk).update(**worker_values)
        if backend_outcome == "missing":
            raise TaskResultDoesNotExist
        return SimpleNamespace(
            args=[task.pk],
            kwargs={},
            status={
                "failed": TaskResultStatus.FAILED,
                "successful": TaskResultStatus.SUCCESSFUL,
                "unexpected": "UNKNOWN",
            }[backend_outcome],
            errors=[],
            return_value={
                "status": SimulatedTask.Status.DONE,
                "result": "Stale backend result",
                "duration": 2.0,
                "completed_at": timezone.now().isoformat(),
            },
        )

    with mock.patch.object(
        type(run_simulated_task), "get_result", side_effect=lookup
    ) as get_result:
        reconciled = reconcile_task_with_backend(stale)
    get_result.assert_called_once_with(task.backend_task_id)
    task.refresh_from_db()
    for field, value in worker_values.items():
        assert getattr(task, field) == value
        assert getattr(reconciled, field) == value
