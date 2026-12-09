"""User-nominated source discovery must not turn amendment summaries into full Acts."""
from lklegis.constitution_lankalaw import direct_pdfs


def test_summary_headings_are_not_downloads_and_duplicate_anchors_collapse():
    html = '''<h2>1st Amendment – Certified – 20/11/1978</h2>
        <p>Amendment of Article 140.</p>
        <a href="/docs/constitution.pdf">View</a>
        <a href="/docs/constitution.pdf">Download</a>
        <a href="/docs/18.pdf">Eighteenth Amendment to the Constitution</a>
        <a href="/shop/constitution">Buy a book</a>
        <a href="/docs/proposed.pdf">Amendment Bill</a>'''
    found = direct_pdfs(html, "https://example.org/constitution/")
    assert set(found) == {"https://example.org/docs/constitution.pdf", "https://example.org/docs/18.pdf"}


def test_empty_listing_does_not_invent_document_urls():
    assert direct_pdfs("<h2>16th Amendment</h2><p>Summary only</p>", "https://example.org/") == {}
