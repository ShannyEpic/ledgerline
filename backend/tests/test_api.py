def _company(client, name="Ferro Analytics"):
    r = client.post("/api/companies", json={"name": name, "sector": "Software"})
    assert r.status_code == 201, r.text
    return r.json()


def _upload(client, company_id, path):
    with open(path, "rb") as f:
        return client.post("/api/documents", data={"company_id": company_id},
                           files={"file": (path.name, f, "application/octet-stream")})


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_company_crud_and_duplicate(client):
    c = _company(client)
    assert client.post("/api/companies", json={"name": "Ferro Analytics"}).status_code == 409
    assert client.get(f"/api/companies/{c['id']}").json()["name"] == "Ferro Analytics"
    assert client.delete(f"/api/companies/{c['id']}").status_code == 204
    assert client.get(f"/api/companies/{c['id']}").status_code == 404


def test_upload_extract_review_dashboard(client, samples):
    c = _company(client)
    pdf = next((samples / "docs").glob("ferro-analytics*board_pack.pdf"))
    r = _upload(client, c["id"], pdf)
    assert r.status_code == 201, r.text
    doc = client.get(f"/api/documents/{r.json()['id']}").json()
    assert doc["status"] == "needs_review"
    assert doc["page_count"] == 3 and doc["kpi_count"] > 0

    pages = client.get(f"/api/documents/{doc['id']}/pages").json()
    assert pages[1]["number"] == 2

    kpis = client.get(f"/api/documents/{doc['id']}/kpis").json()
    revenue = next(k for k in kpis if k["metric"] == "revenue")
    assert revenue["citation_verified"] and revenue["source_page"] == 2
    assert revenue["value"] > 1_000_000  # $000s scaled to dollars

    # Nothing is on the dashboard until a human approves it.
    assert client.get("/api/dashboard").json()["rows"][0]["latest"] == {}

    edited = client.patch(f"/api/kpis/{revenue['id']}",
                          json={"action": "edit", "value": 4_100_000, "note": "restated"}).json()
    assert edited["review_status"] == "edited" and edited["value"] == 4_100_000

    bulk = client.post(f"/api/documents/{doc['id']}/approve-verified").json()
    assert bulk["approved"] == doc["kpi_count"] - 1

    assert client.get(f"/api/documents/{doc['id']}").json()["status"] == "reviewed"
    dash = client.get("/api/dashboard").json()
    assert dash["rows"][0]["latest"]["revenue"]["value"] == 4_100_000
    assert dash["stats"]["kpis_reviewed"] == doc["kpi_count"]
    assert 0 < dash["stats"]["approved_without_edit_rate"] < 1

    series = client.get("/api/kpis/series", params={"metric": "revenue"}).json()
    assert len(series) == 1 and series[0]["company_name"] == "Ferro Analytics"

    csv = client.get(f"/api/companies/{c['id']}/export.csv")
    assert csv.status_code == 200 and "restated" not in csv.text and "revenue" in csv.text


def test_reextract_keeps_human_decisions(client, samples):
    c = _company(client)
    pdf = next((samples / "docs").glob("ferro-analytics*board_pack.pdf"))
    doc_id = _upload(client, c["id"], pdf).json()["id"]
    kpis = client.get(f"/api/documents/{doc_id}/kpis").json()
    client.patch(f"/api/kpis/{kpis[0]['id']}", json={"action": "reject"})
    client.post(f"/api/documents/{doc_id}/reextract")
    after = client.get(f"/api/documents/{doc_id}/kpis").json()
    assert len(after) == len(kpis)
    assert sum(k["review_status"] == "rejected" for k in after) == 1


def test_upload_validation(client, samples):
    c = _company(client)
    bad = client.post("/api/documents", data={"company_id": c["id"]},
                      files={"file": ("notes.txt", b"hello", "text/plain")})
    assert bad.status_code == 415
    pdf = next((samples / "docs").glob("*lender_letter.pdf"))
    assert _upload(client, c["id"], pdf).status_code == 201
    assert _upload(client, c["id"], pdf).status_code == 409  # same file twice
    assert _upload(client, 999, pdf).status_code == 404


def test_excel_upload(client, samples):
    c = _company(client)
    xlsx = next((samples / "docs").glob("*monthly_kpis.xlsx"))
    doc = _upload(client, c["id"], xlsx).json()
    pages = client.get(f"/api/documents/{doc['id']}/pages").json()
    assert pages[0]["label"].startswith("Sheet:")
    assert client.get(f"/api/documents/{doc['id']}/file").content[:2] == b"PK"


def test_reextract_after_full_review_stays_reviewed(client, samples):
    c = _company(client)
    pdf = next((samples / "docs").glob("ferro-analytics*board_pack.pdf"))
    doc_id = _upload(client, c["id"], pdf).json()["id"]
    assert client.get(f"/api/documents/{doc_id}").json()["status"] == "needs_review"
    for k in client.get(f"/api/documents/{doc_id}/kpis").json():
        client.patch(f"/api/kpis/{k['id']}", json={"action": "approve"})
    assert client.get(f"/api/documents/{doc_id}").json()["status"] == "reviewed"

    client.post(f"/api/documents/{doc_id}/reextract")
    doc = client.get(f"/api/documents/{doc_id}").json()
    assert doc["status"] == "reviewed" and doc["pending_count"] == 0
