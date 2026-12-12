"""The accuracy check and the end-to-end walkthrough must keep passing."""
from scripts import accuracy_check, e2e_walkthrough


def test_accuracy_check_all_pass():
    accuracy_check.rows.clear()
    assert accuracy_check.main(write=False) == 0, [r for r in accuracy_check.rows if not r[4]]


def test_every_feature_works_end_to_end():
    e2e_walkthrough.rows.clear()
    assert e2e_walkthrough.main(write=False) == 0, [r for r in e2e_walkthrough.rows if not r[2]]
    assert len(e2e_walkthrough.rows) >= 62


def test_page_policy_allows_the_local_photo_preview(client):
    # The palm/face photo is previewed from a blob: URL made in the browser; it is never uploaded.
    csp = client.get("/").headers["content-security-policy"]
    img = next(d for d in csp.split(";") if d.strip().startswith("img-src"))
    assert "blob:" in img and "*" not in img and "http" not in img
