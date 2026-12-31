"""Small dependency-free PDF 1.4 writer and dashboard PDF renderer."""

from datetime import UTC, datetime

from app.modules.reporting.schemas import DashboardRead, ReportItem

PAGE_WIDTH = 595.28
PAGE_HEIGHT = 841.89
MARGIN = 36.0
BOTTOM_MARGIN = 40.0
CONTENT_WIDTH = PAGE_WIDTH - (MARGIN * 2)


def escape_pdf_text(value: str) -> str:
    """Return text that is safe inside a PDF literal string."""

    cleaned = " ".join(
        "".join(character if character.isprintable() else " " for character in value).split()
    )
    cleaned = cleaned.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    # Keep the content stream representable in WinAnsi/Latin-1. Replace other characters.
    return cleaned.encode("latin-1", "replace").decode("latin-1")


class PdfPage:
    """Drawing operations for one PDF page in PDF user-space points."""

    def __init__(self) -> None:
        self._operations: list[str] = []

    def text(
        self, x: float, y: float, value: str, *, size: float = 9.0, bold: bool = False
    ) -> None:
        escaped = escape_pdf_text(value)
        if not escaped:
            return
        font = "/F2" if bold else "/F1"
        self._operations.append(
            f"BT {font} {size:.2f} Tf 1 0 0 1 {x:.2f} {y:.2f} Tm ({escaped}) Tj ET"
        )

    def line(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self._operations.append(
            f"0.80 w 0.72 0.72 0.72 RG {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S"
        )

    def fill_rect(self, x: float, y: float, width: float, height: float) -> None:
        self._operations.append(
            f"0.94 0.94 0.94 rg {x:.2f} {y:.2f} {width:.2f} {height:.2f} re f 0 0 0 rg"
        )

    def content_bytes(self) -> bytes:
        return ("\n".join(self._operations) + "\n").encode("latin-1", "replace")


class SimplePdfWriter:
    """Write a minimal, valid PDF 1.4 document with Helvetica text."""

    def __init__(self, *, title: str, footer: str = "GRC Nexus") -> None:
        self.title = escape_pdf_text(title)
        self.footer = escape_pdf_text(footer)
        self.pages: list[PdfPage] = []

    def add_page(self) -> PdfPage:
        page = PdfPage()
        self.pages.append(page)
        return page

    @property
    def last_page(self) -> PdfPage:
        if not self.pages:
            return self.add_page()
        return self.pages[-1]

    def to_bytes(self) -> bytes:
        if not self.pages:
            self.add_page()
        total_pages = len(self.pages)
        for index, page in enumerate(self.pages, start=1):
            footer_text = f"{self.footer} - Page {index} of {total_pages}"
            page.line(MARGIN, 28.0, PAGE_WIDTH - MARGIN, 28.0)
            page.text(MARGIN, 16.0, footer_text, size=7.5)

        # Object layout: 1 catalog, 2 pages, 3 regular font, 4 bold font,
        # then page/content object pairs.
        page_object_ids = [5 + (index * 2) for index in range(total_pages)]
        kids = " ".join(f"{object_id} 0 R" for object_id in page_object_ids)
        objects: dict[int, bytes] = {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: f"<< /Type /Pages /Kids [{kids}] /Count {total_pages} >>".encode("ascii"),
            3: (
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
            ),
            4: (
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold "
                b"/Encoding /WinAnsiEncoding >>"
            ),
        }
        for index, page in enumerate(self.pages):
            page_id = page_object_ids[index]
            content_id = page_id + 1
            content = page.content_bytes()
            objects[page_id] = (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH:.2f} {PAGE_HEIGHT:.2f}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")
            objects[content_id] = (
                f"<< /Length {len(content)} >>\nstream\n".encode("ascii") + content + b"endstream"
            )

        payload = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: dict[int, int] = {}
        max_object_id = max(objects)
        for object_id in range(1, max_object_id + 1):
            offsets[object_id] = len(payload)
            payload.extend(f"{object_id} 0 obj\n".encode("ascii"))
            payload.extend(objects[object_id])
            payload.extend(b"\nendobj\n")

        xref_offset = len(payload)
        payload.extend(f"xref\n0 {max_object_id + 1}\n".encode("ascii"))
        payload.extend(b"0000000000 65535 f \n")
        for object_id in range(1, max_object_id + 1):
            payload.extend(f"{offsets[object_id]:010d} 00000 n \n".encode("ascii"))
        payload.extend(
            (
                f"trailer\n<< /Size {max_object_id + 1} /Root 1 0 R >>\n"
                f"startxref\n{xref_offset}\n%%EOF\n"
            ).encode("ascii")
        )
        return bytes(payload)


def _format_percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:g}%"


def _format_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        return value.isoformat(timespec="seconds")
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _format_date(value: object) -> str:
    return "-" if value is None else str(value)


def _format_counts(counts: dict[str, int]) -> list[list[str]]:
    return [[status.replace("_", " "), str(count)] for status, count in counts.items()]


class _DashboardLayout:
    """Paginated table layout on top of SimplePdfWriter."""

    ROW_HEIGHT = 14.0
    HEADER_HEIGHT = 16.0
    BODY_SIZE = 8.0
    HEADER_SIZE = 8.0

    def __init__(self, writer: SimplePdfWriter) -> None:
        self.writer = writer
        self.page = writer.add_page()
        self.y = PAGE_HEIGHT - MARGIN

    def new_page(self) -> None:
        self.page = self.writer.add_page()
        self.y = PAGE_HEIGHT - MARGIN

    def ensure_space(self, height: float) -> None:
        if self.y - height < BOTTOM_MARGIN:
            self.new_page()

    def title(self, value: str) -> None:
        self.page.text(MARGIN, self.y - 14, value, size=16, bold=True)
        self.y -= 24

    def meta(self, label: str, value: str) -> None:
        self.page.text(MARGIN, self.y - 9, f"{label}: {value}", size=8.5)
        self.y -= 12

    def heading(self, value: str) -> None:
        self.ensure_space(28)
        self.y -= 8
        self.page.text(MARGIN, self.y - 9, value, size=11, bold=True)
        self.y -= 18

    def note(self, value: str) -> None:
        self.ensure_space(14)
        self.page.text(MARGIN, self.y - 9, value, size=8)
        self.y -= 14

    def _truncate(self, value: str, width: float, size: float) -> str:
        max_characters = max(3, int(width / (size * 0.52)))
        clean = " ".join(value.split())
        if len(clean) <= max_characters:
            return clean
        if max_characters <= 3:
            return clean[:max_characters]
        return clean[: max_characters - 3] + "..."

    def table(self, headers: list[str], rows: list[list[str]], widths: list[float]) -> None:
        total_weight = sum(widths)
        column_widths = [CONTENT_WIDTH * width / total_weight for width in widths]

        def draw_header() -> None:
            self.ensure_space(self.HEADER_HEIGHT)
            header_y = self.y - self.HEADER_HEIGHT
            self.page.fill_rect(MARGIN, header_y, CONTENT_WIDTH, self.HEADER_HEIGHT)
            x = MARGIN
            for header, width in zip(headers, column_widths, strict=True):
                self.page.text(
                    x + 3,
                    self.y - 11,
                    self._truncate(header, width - 6, self.HEADER_SIZE),
                    size=self.HEADER_SIZE,
                    bold=True,
                )
                x += width
            self.y = header_y
            self.page.line(MARGIN, self.y, MARGIN + CONTENT_WIDTH, self.y)

        draw_header()
        for row in rows:
            if self.y - self.ROW_HEIGHT < BOTTOM_MARGIN:
                self.new_page()
                draw_header()
            row_y = self.y - self.ROW_HEIGHT
            x = MARGIN
            for value, width in zip(row, column_widths, strict=True):
                self.page.text(
                    x + 3,
                    self.y - 10,
                    self._truncate(value, width - 6, self.BODY_SIZE),
                    size=self.BODY_SIZE,
                )
                x += width
            self.y = row_y
            self.page.line(MARGIN, self.y, MARGIN + CONTENT_WIDTH, self.y)


def _item_rows(items: list[ReportItem]) -> list[list[str]]:
    return [
        [
            item.kind.replace("_", " "),
            item.code,
            item.title,
            item.status.replace("_", " "),
            _format_date(item.due_date),
            item.owner or "-",
            item.detail or "-",
        ]
        for item in items
    ]


def render_dashboard_pdf(
    dashboard: DashboardRead,
    *,
    organization_name: str,
    generated_by: str | None = None,
) -> bytes:
    """Render a dashboard read model into a multi-page PDF document."""

    writer = SimplePdfWriter(title="GRC Nexus Executive Dashboard")
    layout = _DashboardLayout(writer)
    controls = dashboard.controls
    risks = dashboard.risks
    evidence = dashboard.evidence
    documents = dashboard.documents
    audits = dashboard.audits
    approvals = dashboard.approvals
    soa = dashboard.soa
    remediation = dashboard.remediation

    layout.title("GRC Nexus Executive Dashboard")
    layout.meta("Organization", organization_name)
    layout.meta("Generated at", _format_datetime(dashboard.generated_at))
    layout.meta("Generated by", generated_by or "Scheduled export")
    layout.meta(
        "Window", f"{dashboard.window_days} days (as of {dashboard.as_of_date.isoformat()})"
    )

    layout.heading("Executive summary")
    layout.table(
        ["Area", "Metric", "Value"],
        [
            ["Controls", "Total", str(controls.total)],
            ["Controls", "Implemented", str(controls.implemented)],
            ["Controls", "Not assessed", str(controls.not_assessed)],
            ["Controls", "Needs improvement", str(controls.needs_improvement)],
            [
                "Controls",
                "Implementation rate",
                _format_percent(controls.implementation_rate_percent),
            ],
            [
                "Controls",
                "Assessment coverage",
                _format_percent(controls.assessment_coverage_percent),
            ],
            ["Controls", "Overdue reviews", str(controls.overdue_reviews)],
            ["Controls", "Upcoming reviews", str(controls.upcoming_reviews)],
            ["Risks", "Total", str(risks.total)],
            ["Risks", "Open", str(risks.open)],
            ["Risks", "High residual", str(risks.high_residual)],
            ["Risks", "Unscored residual", str(risks.unscored_residual)],
            ["Risks", "Overdue treatments", str(risks.overdue_treatments)],
            ["Evidence", "Total", str(evidence.total)],
            ["Evidence", "Overdue reviews", str(evidence.overdue_reviews)],
            ["Evidence", "Upcoming reviews", str(evidence.upcoming_reviews)],
            ["Documents", "Total", str(documents.total)],
            ["Documents", "Overdue reviews", str(documents.overdue_reviews)],
            ["Documents", "Upcoming reviews", str(documents.upcoming_reviews)],
            ["Audits", "Total", str(audits.total)],
            ["Audits", "Test pass rate", _format_percent(audits.test_pass_rate_percent)],
            ["Audits", "Controls tested", str(audits.audit_controls_total)],
            ["Audits", "Findings total", str(audits.findings_total)],
            ["Audits", "Open findings", str(audits.open_findings)],
            ["Audits", "Overdue findings", str(audits.overdue_findings)],
            ["Actions", "Total", str(audits.actions_total)],
            ["Actions", "Open", str(audits.open_actions)],
            ["Actions", "Overdue", str(audits.overdue_actions)],
            ["Actions", "Due soon", str(audits.due_soon_actions)],
            ["Approvals", "Pending decisions", str(approvals.total_pending)],
            ["Approvals", "Audit plans pending", str(approvals.audit_plans_pending)],
            ["Approvals", "Action closures pending", str(approvals.action_closures_pending)],
            ["Approvals", "Risk acceptances pending", str(approvals.risk_acceptances_pending)],
            ["SoA", "Total entries", str(soa.total)],
            ["SoA", "Applicable", str(soa.applicable)],
            ["SoA", "Not applicable", str(soa.not_applicable)],
            ["SoA", "Not assessed", str(soa.not_assessed)],
            ["SoA", "Approved", str(soa.approved)],
            ["SoA", "Approval rate", _format_percent(soa.approval_rate_percent)],
            ["Remediation", "Escalations total", str(remediation.total)],
            ["Remediation", "Escalations open", str(remediation.open)],
            ["Remediation", "Escalations overdue", str(remediation.overdue_open)],
            ["Remediation", "Escalations resolved", str(remediation.resolved)],
        ],
        [1.2, 2.2, 1.4],
    )

    status_tables = (
        ("Control status breakdown", controls.by_status),
        ("Risk status breakdown", risks.by_status),
        ("Evidence status breakdown", evidence.by_status),
        ("Document status breakdown", documents.by_status),
        ("Audit status breakdown", audits.by_status),
        ("Action status breakdown", audits.actions_by_status),
        ("Open findings by severity", audits.open_findings_by_severity),
    )
    for heading, counts in status_tables:
        layout.heading(heading)
        layout.table(["Status", "Count"], _format_counts(counts), [4.0, 1.0])

    item_headers = ["Kind", "Code", "Title", "Status", "Due date", "Owner", "Detail"]
    item_widths = [0.9, 1.1, 2.3, 1.0, 0.9, 1.1, 1.2]
    layout.heading("Overdue items")
    layout.table(
        item_headers,
        _item_rows(dashboard.overdue_items) or [["-", "-", "No overdue items", "-", "-", "-", "-"]],
        item_widths,
    )
    layout.heading("Upcoming items")
    layout.table(
        item_headers,
        _item_rows(dashboard.upcoming_items)
        or [["-", "-", "No upcoming items", "-", "-", "-", "-"]],
        item_widths,
    )

    layout.heading("Recent activity")
    if dashboard.recent_activity:
        layout.table(
            ["Action", "Entity", "Actor", "Occurred at"],
            [
                [
                    item.action.replace("_", " "),
                    f"{item.entity_type} {item.entity_id or '-'}".strip(),
                    item.actor_display_name or "System",
                    _format_datetime(item.occurred_at),
                ]
                for item in dashboard.recent_activity
            ],
            [1.6, 1.8, 1.6, 1.5],
        )
    else:
        layout.note("No recent activity is available in this export scope.")

    return writer.to_bytes()


def dashboard_row_count(dashboard: DashboardRead) -> int:
    """Return a deterministic row estimate for scheduled run metadata."""

    return 43 + len(dashboard.overdue_items) + len(dashboard.upcoming_items)
