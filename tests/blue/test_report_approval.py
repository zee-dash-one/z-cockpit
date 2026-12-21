import json


def test_only_latest_successful_completion_request_can_close_task(client, conn):
    task = client.post("/api/tasks", json={"scope": "projeto", "project": "alpha",
                                           "title": "Medir ranking", "assigned_to": "codex"}).json()
    path = f"/api/tasks/{task['id']}"
    def dispatch():
        return client.post(path + "/dispatch", json={"agent": "codex", "tier": "light"}).json()["job"]["id"]

    def finish(job, request):
        report = {"structured": True, "precisa": [request]}
        conn.execute("UPDATE jobs SET state='done', report_json=? WHERE id=?", (json.dumps(report), job))
        conn.commit()

    first = dispatch()
    finish(first, "Aprovar o deploy em produção")
    assert client.get(path).json()["completion_job_id"] is None
    request = f"Aprovar a conclusão de {task['ref']} no Cockpit."
    finish(first, request)
    assert client.get(path).json()["completion_job_id"] == first
    second = dispatch()
    assert client.post(f"{path}/complete-run/{first}").status_code == 409
    finish(second, request)
    result = client.post(f"{path}/complete-run/{second}")
    assert result.status_code == 200
    assert result.json()["status"] == "feita"
    assert client.post(f"{path}/complete-run/{second}").status_code == 409
    assert conn.execute("SELECT count(*) FROM task_events WHERE task_id=? AND action='complete'",
                        (task["id"],)).fetchone()[0] == 1
