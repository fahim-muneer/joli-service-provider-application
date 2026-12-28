
from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from apps.invoices.serializers import CustomerInvoiceSerializer


def _safe_text(value):
    """Escape database values before placing them in ReportLab paragraphs."""
    return escape(str(value if value is not None else ""))


def _money(value, currency):
    return f"{currency} {_safe_text(value)}"


def generate_invoice_pdf(invoice):
    """
    Generate a PDF from an already-issued invoice.

    The invoice and payment values are read-only. Payment totals use the
    same serializer calculations as the customer invoice API.
    """
    invoice_data = CustomerInvoiceSerializer(invoice).data
    currency = invoice.currency

    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f"Invoice {invoice.invoice_number}",
        author="Joli",
        subject="Service invoice",
    )

    styles = getSampleStyleSheet()

    styles.add(
        ParagraphStyle(
            name="JoliBrand",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=23,
            leading=27,
            textColor=colors.HexColor("#b58a00"),
            alignment=TA_LEFT,
            spaceAfter=2 * mm,
        )
    )

    styles.add(
        ParagraphStyle(
            name="InvoiceHeading",
            parent=styles["Heading1"],
            fontSize=17,
            leading=21,
            alignment=TA_RIGHT,
            textColor=colors.HexColor("#202020"),
        )
    )

    styles.add(
        ParagraphStyle(
            name="SmallMuted",
            parent=styles["Normal"],
            fontSize=8,
            leading=11,
            textColor=colors.HexColor("#666666"),
        )
    )

    styles.add(
        ParagraphStyle(
            name="TableCell",
            parent=styles["Normal"],
            fontSize=8,
            leading=11,
        )
    )

    styles.add(
        ParagraphStyle(
            name="TableCellRight",
            parent=styles["TableCell"],
            alignment=TA_RIGHT,
        )
    )

    story = []

    # Document heading.
    heading = Table(
        [[
            Paragraph("JOLI", styles["JoliBrand"]),
            Paragraph("INVOICE", styles["InvoiceHeading"]),
        ]],
        colWidths=[85 * mm, 85 * mm],
    )
    heading.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LINEBELOW", (0, 0), (-1, -1), 1, colors.HexColor("#d9a900")),
            ]
        )
    )
    story.extend([heading, Spacer(1, 8 * mm)])

    # Invoice metadata.
    issued_at = (
        timezone.localtime(invoice.issued_at).strftime("%d %b %Y")
        if invoice.issued_at
        else "—"
    )
    due_at = (
        timezone.localtime(invoice.due_at).strftime("%d %b %Y")
        if invoice.due_at
        else "—"
    )

    metadata = [
        [
            Paragraph("<b>Invoice number</b>", styles["Normal"]),
            Paragraph(_safe_text(invoice.invoice_number), styles["Normal"]),
            Paragraph("<b>Issue date</b>", styles["Normal"]),
            Paragraph(_safe_text(issued_at), styles["Normal"]),
        ],
        [
            Paragraph("<b>Booking reference</b>", styles["Normal"]),
            Paragraph(
                _safe_text(invoice.booking.reference or invoice.booking_id),
                styles["Normal"],
            ),
            Paragraph("<b>Due date</b>", styles["Normal"]),
            Paragraph(_safe_text(due_at), styles["Normal"]),
        ],
    ]

    metadata_table = Table(
        metadata,
        colWidths=[31 * mm, 54 * mm, 25 * mm, 60 * mm],
    )
    metadata_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f7f7f7")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#dddddd")),
                ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#e5e5e5")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.extend([metadata_table, Spacer(1, 8 * mm)])

    # Customer and provider details.
    parties = [
        [
            Paragraph("<b>BILLED TO</b>", styles["SmallMuted"]),
            Paragraph("<b>SERVICE PROVIDER</b>", styles["SmallMuted"]),
        ],
        [
            Paragraph(
                f"<b>{_safe_text(invoice.customer_name)}</b><br/>"
                f"Phone: {_safe_text(invoice.customer_phone)}<br/>"
                f"Email: {_safe_text(invoice.customer_email) or '—'}",
                styles["Normal"],
            ),
            Paragraph(
                f"<b>{_safe_text(invoice.provider_name)}</b><br/>"
                f"{_safe_text(invoice.provider_business_name)}",
                styles["Normal"],
            ),
        ],
    ]

    parties_table = Table(parties, colWidths=[85 * mm, 85 * mm])
    parties_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f7f7f7")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#dddddd")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.extend([parties_table, Spacer(1, 8 * mm)])

    # Invoice line items.
    story.append(Paragraph("Service details", styles["Heading2"]))

    item_rows = [[
        "Description",
        "Qty",
        "Unit price",
        "Discount",
        "Tax",
        "Total",
    ]]

    for item in invoice_data["items"]:
        item_rows.append(
            [
                Paragraph(_safe_text(item["description"]), styles["TableCell"]),
                Paragraph(_safe_text(item["quantity"]), styles["TableCellRight"]),
                Paragraph(
                    _money(item["unit_price"], currency),
                    styles["TableCellRight"],
                ),
                Paragraph(
                    _money(item["discount_amount"], currency),
                    styles["TableCellRight"],
                ),
                Paragraph(
                    _money(item["tax_amount"], currency),
                    styles["TableCellRight"],
                ),
                Paragraph(
                    _money(item["total_amount"], currency),
                    styles["TableCellRight"],
                ),
            ]
        )

    items_table = Table(
        item_rows,
        colWidths=[59 * mm, 14 * mm, 29 * mm, 25 * mm, 20 * mm, 23 * mm],
        repeatRows=1,
    )
    items_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#292929")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 7),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#dddddd")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
                    colors.white,
                    colors.HexColor("#f8f8f8"),
                ]),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.extend([items_table, Spacer(1, 7 * mm)])

    # Financial summary.
    totals = [
        ["Service subtotal", _money(invoice_data["service_subtotal"], currency)],
        ["Discount", _money(invoice_data["discount_amount"], currency)],
        ["Tax", _money(invoice_data["tax_amount"], currency)],
        ["Invoice total", _money(invoice_data["total_amount"], currency)],
        ["Amount paid", _money(invoice_data["amount_paid"], currency)],
        [
            "Outstanding balance",
            _money(invoice_data["outstanding_balance"], currency),
        ],
    ]

    totals_table = Table(
        [
            [
                Paragraph(f"<b>{_safe_text(label)}</b>", styles["Normal"]),
                Paragraph(
                    f"<b>{amount}</b>",
                    ParagraphStyle(
                        "TotalValue",
                        parent=styles["Normal"],
                        alignment=TA_RIGHT,
                    ),
                ),
            ]
            for label, amount in totals
        ],
        colWidths=[65 * mm, 45 * mm],
        hAlign="RIGHT",
    )

    totals_table.setStyle(
        TableStyle(
            [
                ("LINEABOVE", (0, 3), (-1, 3), 1, colors.HexColor("#d9a900")),
                ("BACKGROUND", (0, 3), (-1, 3), colors.HexColor("#fff9e6")),
                ("BACKGROUND", (0, 5), (-1, 5), colors.HexColor("#f7f7f7")),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.extend([totals_table, Spacer(1, 7 * mm)])

    # Payment status and invoice notes.
    story.append(
        Paragraph(
            f"<b>Payment status:</b> {_safe_text(invoice_data['payment_status']).replace('_', ' ').title()}",
            styles["Normal"],
        )
    )

    if invoice.notes:
        story.extend(
            [
                Spacer(1, 4 * mm),
                Paragraph("Service notes", styles["Heading3"]),
                Paragraph(_safe_text(invoice.notes).replace("\n", "<br/>"), styles["Normal"]),
            ]
        )

    story.extend(
        [
            Spacer(1, 12 * mm),
            Paragraph(
                "Thank you for choosing Joli.",
                ParagraphStyle(
                    "FooterMessage",
                    parent=styles["Normal"],
                    alignment=TA_CENTER,
                    textColor=colors.HexColor("#666666"),
                ),
            ),
        ]
    )

    document.build(story)

    buffer.seek(0)
    return buffer
