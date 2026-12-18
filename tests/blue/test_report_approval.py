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


def test_conversation_pairs_saved_instructions_and_runs_without_internal_prompts(client, conn):
    t = client.post("/api/tasks", json={"scope": "projeto", "project": "alpha", "title": "Editar capa"}).json()
    path = f"/api/tasks/{t['id']}"
    ids = []
    for instruction in ["Trocar a cor", "Aumentar o título"]:
        job = client.post(path + "/dispatch", json={"agent": "codex", "tier": "light",
                                                     "instruction": instruction}).json()["job"]
        ids.append(job["id"])
        assert client.post(f"{path}/complete-run/{job['id']}?manual=true").status_code == 409
        conn.execute("UPDATE jobs SET state='done',report_json=? WHERE id=?",
                     (json.dumps({"structured": True, "feito": [instruction]}), job["id"]))
        conn.commit()
    rows = client.get(path + "/reports?conversation=true").json()["reports"]
    assert [r["instruction"] for r in rows] == ["Aumentar o título", "Trocar a cor"]
    assert [r["job_id"] for r in rows] == ids[::-1]
    assert all("payload" not in r and "prompt" not in r for r in rows)
    assert client.post(f"{path}/complete-run/{ids[0]}?manual=true").status_code == 409
    assert client.post(f"{path}/complete-run/{ids[1]}?manual=true").json()["status"] == "feita"
