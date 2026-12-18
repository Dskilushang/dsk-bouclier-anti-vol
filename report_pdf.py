import datetime
import io
import os
import re
import unicodedata

from fpdf import FPDF
from fpdf.enums import XPos, YPos

DEJAVU_REGULAR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
DEJAVU_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SAFE_FILENAME_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def _fmt_utc(ts_ms):
    if not ts_ms:
        return "—"
    try:
        dt = datetime.datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=datetime.timezone.utc)
        return dt.strftime("%d/%m/%Y %H:%M:%S UTC")
    except Exception:
        return "—"


def _fmt_sec_utc(ts_sec):
    if not ts_sec:
        return "—"
    try:
        dt = datetime.datetime.fromtimestamp(float(ts_sec), tz=datetime.timezone.utc)
        return dt.strftime("%d/%m/%Y %H:%M:%S UTC")
    except Exception:
        return "—"


def safe_pdf_filename(device_name):
    raw = unicodedata.normalize("NFKD", device_name or "appareil").encode("ascii", "ignore").decode("ascii")
    slug = SAFE_FILENAME_RE.sub("-", raw.strip()).strip("-").lower()
    if not slug:
        slug = "appareil"
    slug = slug[:40]
    stamp = datetime.datetime.now(tz=datetime.timezone.utc).strftime("%Y%m%d-%H%M")
    return f"rapport-antivol-{slug}-{stamp}.pdf"


class _ReportPDF(FPDF):
    def __init__(self, use_unicode=True):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.use_unicode = use_unicode
        if use_unicode:
            self.add_font("DV", "", DEJAVU_REGULAR)
            self.add_font("DV", "B", DEJAVU_BOLD)
            self.font_name = "DV"
        else:
            self.font_name = "Helvetica"
        self.set_auto_page_break(auto=True, margin=16)
        self.alias_nb_pages()

    def t(self, text):
        s = str(text if text is not None else "—")
        if self.use_unicode:
            return s
        return (
            s.replace("—", "-")
            .replace("–", "-")
            .replace("’", "'")
            .replace("«", '"')
            .replace("»", '"')
            .replace("…", "...")
            .replace("·", "|")
            .encode("latin-1", "replace")
            .decode("latin-1")
        )

    def footer(self):
        self.set_y(-12)
        self.set_font(self.font_name, "", 7.5)
        self.set_text_color(110, 125, 150)
        self.cell(
            0,
            6,
            self.t(f"Bouclier Anti-Vol — Document confidentiel d'aide au dépôt de plainte · Page {self.page_no()}/{{nb}}"),
            align="C",
        )


def _draw_locations_header(pdf):
    pdf.set_fill_color(17, 26, 46)
    pdf.set_text_color(235, 242, 255)
    pdf.set_font(pdf.font_name, "B", 8)
    widths = [40, 27, 27, 22, 18, 56]
    labels = ["Date / heure (UTC)", "Latitude", "Longitude", "Précision", "Batterie", "Carte (Google Maps)"]
    for w, label in zip(widths, labels):
        pdf.cell(w, 7, pdf.t(label), border=0, fill=True, align="L")
    pdf.ln(7)
    return widths


def build_device_pdf(device, locations, photos, uploads_dir, max_photos=20, certificate=None):
    use_unicode = os.path.exists(DEJAVU_REGULAR) and os.path.exists(DEJAVU_BOLD)
    pdf = _ReportPDF(use_unicode=use_unicode)
    pdf.add_page()

    # Header banner
    pdf.set_fill_color(10, 14, 26)
    pdf.rect(0, 0, 210, 32, style="F")
    pdf.set_fill_color(56, 132, 255)
    pdf.rect(0, 32, 210, 1.5, style="F")

    pdf.set_xy(10, 8)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font(pdf.font_name, "B", 16)
    pdf.cell(0, 8, pdf.t("Bouclier Anti-Vol — Rapport de suivi"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_x(10)
    pdf.set_text_color(170, 194, 235)
    pdf.set_font(pdf.font_name, "", 9)
    gen_at = datetime.datetime.now(tz=datetime.timezone.utc).strftime("%d/%m/%Y à %H:%M:%S UTC")
    pdf.cell(0, 6, pdf.t(f"Journal des positions et captures photo · Généré le {gen_at}"))

    pdf.set_xy(10, 39)
    pdf.set_text_color(20, 30, 48)
    pdf.set_font(pdf.font_name, "B", 11)
    pdf.cell(0, 7, pdf.t("1. Fiche de l'appareil"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    last_loc = locations[0] if locations else None
    pdf.set_fill_color(242, 246, 252)
    pdf.set_draw_color(210, 222, 240)
    pdf.rect(10, pdf.get_y(), 190, 38, style="FD")
    y0 = pdf.get_y() + 3

    info_rows = [
        ("Nom de l'appareil", device.get("name") or "Téléphone"),
        ("Identifiant", device.get("device_id") or "—"),
        ("Enregistré le", _fmt_sec_utc(device.get("created_at"))),
        ("Dernier signal", _fmt_sec_utc(device.get("last_seen"))),
        ("Statistiques", f"{len(locations)} position(s) · {len(photos)} photo(s) enregistrée(s)"),
    ]
    pdf.set_font(pdf.font_name, "", 8.5)
    for i, (k, v) in enumerate(info_rows):
        pdf.set_xy(14, y0 + i * 5.2)
        pdf.set_font(pdf.font_name, "B", 8.5)
        pdf.set_text_color(45, 62, 92)
        pdf.cell(38, 5, pdf.t(k + " :"))
        pdf.set_font(pdf.font_name, "", 8.5)
        pdf.set_text_color(18, 26, 40)
        pdf.cell(144, 5, pdf.t(v))

    pdf.set_xy(14, y0 + 27.5)
    pdf.set_font(pdf.font_name, "B", 8.5)
    pdf.set_text_color(45, 62, 92)
    pdf.cell(38, 5, pdf.t("Dernière position :"))
    pdf.set_font(pdf.font_name, "", 8.5)
    if last_loc and last_loc.get("lat") is not None and last_loc.get("lng") is not None:
        lat, lng = float(last_loc["lat"]), float(last_loc["lng"])
        maps_url = f"https://www.google.com/maps?q={lat:.6f},{lng:.6f}"
        pdf.set_text_color(30, 80, 180)
        pdf.cell(144, 5, pdf.t(f"{lat:.6f}, {lng:.6f} (ouvrir Google Maps)"), link=maps_url)
    else:
        pdf.set_text_color(100, 110, 130)
        pdf.cell(144, 5, pdf.t("Aucune position enregistrée"))

    pdf.set_xy(10, y0 + 39)
    pdf.set_fill_color(255, 249, 235)
    pdf.set_draw_color(235, 204, 130)
    pdf.rect(10, pdf.get_y(), 190, 13, style="FD")
    pdf.set_xy(14, pdf.get_y() + 2)
    pdf.set_font(pdf.font_name, "B", 8)
    pdf.set_text_color(120, 82, 10)
    pdf.cell(0, 4.5, pdf.t("Informations à compléter pour le dépôt de plainte :"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_x(14)
    pdf.set_font(pdf.font_name, "", 8)
    pdf.cell(0, 4.5, pdf.t("IMEI (*#06#) : __________________________     Opérateur / n° : __________________________"))

    # Section 2: Locations table
    pdf.set_xy(10, pdf.get_y() + 10)
    pdf.set_text_color(20, 30, 48)
    pdf.set_font(pdf.font_name, "B", 11)
    pdf.cell(0, 7, pdf.t(f"2. Historique des positions GPS ({len(locations)})"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    if not locations:
        pdf.set_font(pdf.font_name, "", 8.5)
        pdf.set_text_color(100, 110, 130)
        pdf.cell(0, 7, pdf.t("Aucune position enregistrée pour cet appareil."), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        widths = _draw_locations_header(pdf)
        for idx, loc in enumerate(locations):
            if pdf.get_y() > 270:
                pdf.add_page()
                widths = _draw_locations_header(pdf)
            fill = idx % 2 == 1
            pdf.set_fill_color(244, 247, 252) if fill else pdf.set_fill_color(255, 255, 255)
            pdf.set_font(pdf.font_name, "", 7.5)
            pdf.set_text_color(25, 35, 55)

            lat = loc.get("lat")
            lng = loc.get("lng")
            acc = loc.get("acc")
            bat = loc.get("battery")
            lat_s = f"{float(lat):.6f}" if lat is not None else "—"
            lng_s = f"{float(lng):.6f}" if lng is not None else "—"
            acc_s = f"±{round(float(acc))} m" if acc is not None else "—"
            bat_s = f"{round(float(bat))} %" if bat is not None else "—"
            maps_url = (
                f"https://www.google.com/maps?q={float(lat):.6f},{float(lng):.6f}"
                if lat is not None and lng is not None
                else None
            )

            pdf.cell(widths[0], 6, pdf.t(_fmt_utc(loc.get("ts"))), fill=fill)
            pdf.cell(widths[1], 6, pdf.t(lat_s), fill=fill)
            pdf.cell(widths[2], 6, pdf.t(lng_s), fill=fill)
            pdf.cell(widths[3], 6, pdf.t(acc_s), fill=fill)
            pdf.cell(widths[4], 6, pdf.t(bat_s), fill=fill)
            if maps_url:
                pdf.set_text_color(30, 80, 180)
                pdf.cell(widths[5], 6, pdf.t("Voir sur Google Maps"), fill=fill, link=maps_url)
            else:
                pdf.cell(widths[5], 6, "—", fill=fill)
            pdf.ln(6)

    # Section 3: Photos
    if pdf.get_y() > 230:
        pdf.add_page()
    else:
        pdf.ln(8)
    pdf.set_text_color(20, 30, 48)
    pdf.set_font(pdf.font_name, "B", 11)
    shown_photos = photos[:max_photos]
    suffix = f" (les {len(shown_photos)} plus récentes sur {len(photos)})" if len(photos) > len(shown_photos) else f" ({len(photos)})"
    pdf.cell(0, 7, pdf.t("3. Photos capturées" + suffix), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    if not shown_photos:
        pdf.set_font(pdf.font_name, "", 8.5)
        pdf.set_text_color(100, 110, 130)
        pdf.cell(0, 7, pdf.t("Aucune photo enregistrée pour cet appareil."), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        col_w = 90
        gap = 10
        img_h = 62
        card_h = img_h + 16
        x_start = 10
        col = 0
        row_y = pdf.get_y() + 2

        for idx, p in enumerate(shown_photos):
            fpath = os.path.join(uploads_dir, str(p.get("file", "")))
            if not os.path.isfile(fpath):
                continue
            if col == 0 and row_y + card_h > 276:
                pdf.add_page()
                row_y = 14
            x = x_start + col * (col_w + gap)
            pdf.set_fill_color(246, 248, 252)
            pdf.set_draw_color(210, 222, 240)
            pdf.rect(x, row_y, col_w, card_h, style="FD")
            try:
                with open(fpath, "rb") as fh:
                    img_bytes = fh.read()
                pdf.image(io.BytesIO(img_bytes), x=x + 2, y=row_y + 2, w=col_w - 4, h=img_h, keep_aspect_ratio=True)
            except Exception:
                pdf.set_xy(x + 4, row_y + 25)
                pdf.set_font(pdf.font_name, "", 8)
                pdf.set_text_color(140, 60, 60)
                pdf.cell(col_w - 8, 5, pdf.t("Image illisible"), align="C")

            kind = "Auto" if p.get("auto") else "Manuelle"
            pdf.set_xy(x + 2.5, row_y + img_h + 3)
            pdf.set_font(pdf.font_name, "B", 7.2)
            pdf.set_text_color(30, 42, 68)
            pdf.cell(col_w - 5, 4, pdf.t(f"#{idx + 1} · {kind} · {_fmt_utc(p.get('ts'))}"))

            pdf.set_xy(x + 2.5, row_y + img_h + 8)
            pdf.set_font(pdf.font_name, "", 7)
            if p.get("lat") is not None and p.get("lng") is not None:
                plat, plng = float(p["lat"]), float(p["lng"])
                pdf.set_text_color(30, 80, 180)
                pdf.cell(
                    col_w - 5,
                    4,
                    pdf.t(f"GPS : {plat:.5f}, {plng:.5f} (Maps)"),
                    link=f"https://www.google.com/maps?q={plat:.6f},{plng:.6f}",
                )
            else:
                pdf.set_text_color(110, 120, 140)
                pdf.cell(col_w - 5, 4, pdf.t("GPS : non disponible"))

            col += 1
            if col == 2:
                col = 0
                row_y += card_h + 6

        if col == 1:
            row_y += card_h + 6
        pdf.set_y(row_y)

    # Legal note
    if pdf.get_y() > 258:
        pdf.add_page()
    else:
        pdf.ln(6)
    pdf.set_font(pdf.font_name, "", 7.5)
    pdf.set_text_color(95, 108, 130)
    pdf.multi_cell(
        0,
        4.2,
        pdf.t(
            "Note : les horodatages sont exprimés en UTC. Les coordonnées proviennent du capteur GPS du téléphone "
            "et comportent une marge de précision indiquée en mètres. Ce document est fourni à titre informatif pour "
            "accompagner un dépôt de plainte auprès des autorités compétentes. Usage réservé aux appareils appartenant "
            "à l'utilisateur ou suivis avec l'accord de leur propriétaire."
        ),
    )

    _add_certificate_page(pdf, certificate)
    return bytes(pdf.output())


def _qr_png(url):
    import qrcode

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=5,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _add_certificate_page(pdf, certificate):
    if not certificate:
        return
    pdf.add_page()
    pdf.set_fill_color(10, 14, 26)
    pdf.rect(0, 0, 210, 32, style="F")
    pdf.set_fill_color(56, 132, 255)
    pdf.rect(0, 32, 210, 1.5, style="F")
    pdf.set_xy(10, 9)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font(pdf.font_name, "B", 15)
    pdf.cell(0, 8, pdf.t("Vérification d'intégrité — DSK Bouclier Anti-Vol"))

    pdf.set_xy(12, 45)
    pdf.set_text_color(20, 30, 48)
    pdf.set_font(pdf.font_name, "B", 10)
    pdf.cell(0, 7, pdf.t("Référence du document : " + str(certificate.get("document_id", "—"))))

    digest = str(certificate.get("snapshot_sha256", ""))
    pdf.set_xy(12, 58)
    pdf.set_font(pdf.font_name, "B", 9)
    pdf.cell(136, 6, pdf.t("Empreinte SHA-256 des données du dossier :"))
    pdf.set_xy(12, 66)
    pdf.set_font(pdf.font_name, "", 7.5)
    pdf.multi_cell(136, 4.5, pdf.t(digest))

    verify_url = str(certificate.get("verification_url", ""))
    pdf.image(io.BytesIO(_qr_png(verify_url)), x=158, y=48, w=36, h=36)
    pdf.set_xy(151, 86)
    pdf.set_font(pdf.font_name, "", 7)
    pdf.set_text_color(75, 90, 115)
    pdf.cell(50, 5, pdf.t("Scanner pour vérifier"), align="C")

    pdf.set_xy(12, 101)
    pdf.set_text_color(25, 38, 58)
    pdf.set_font(pdf.font_name, "B", 9)
    pdf.cell(0, 6, pdf.t("Vérification en ligne"))
    pdf.set_xy(12, 109)
    pdf.set_font(pdf.font_name, "", 8)
    pdf.multi_cell(
        184,
        5,
        pdf.t(
            "La page ouverte par le QR vérifie que l'empreinte SHA-256 des données conservées "
            "par DSK correspond à l'empreinte enregistrée et affiche l'empreinte du fichier PDF "
            "original. Pour contrôler le PDF lui-même, calculez son SHA-256 sur votre appareil et "
            "comparez-le à celui affiché en ligne."
        ),
    )

    pdf.set_xy(12, pdf.get_y() + 4)
    pdf.set_text_color(120, 72, 18)
    pdf.set_font(pdf.font_name, "B", 8)
    pdf.multi_cell(
        184,
        4.5,
        pdf.t(
            "Limites importantes : cette empreinte est un contrôle d'intégrité technique, pas une "
            "signature électronique qualifiée, un constat de police, une certification officielle, "
            "ni une preuve que les déclarations ou les images sont vraies. DSK n'est ni la Police, "
            "ni le S.I.C., ni un opérateur télécom. Le document doit être remis directement à "
            "l'autorité ou à l'opérateur compétent."
        ),
    )


def _field(pdf, label, value):
    x = pdf.l_margin
    y = pdf.get_y()
    label_w = 58
    value_w = pdf.w - pdf.r_margin - x - label_w
    pdf.set_xy(x, y)
    pdf.set_font(pdf.font_name, "B", 8.5)
    pdf.set_text_color(45, 62, 92)
    pdf.cell(label_w, 6, pdf.t(label + " :"))
    pdf.set_xy(x + label_w, y)
    pdf.set_font(pdf.font_name, "", 8.5)
    pdf.set_text_color(18, 26, 40)
    pdf.multi_cell(value_w, 6, pdf.t(value if value not in (None, "") else "—"))


def _section_title(pdf, title):
    pdf.ln(3)
    pdf.set_fill_color(232, 239, 250)
    pdf.set_text_color(20, 42, 78)
    pdf.set_font(pdf.font_name, "B", 10)
    pdf.cell(0, 7, pdf.t(title), fill=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(1)


def build_incident_pdf(report, certificate=None):
    use_unicode = os.path.exists(DEJAVU_REGULAR) and os.path.exists(DEJAVU_BOLD)
    pdf = _ReportPDF(use_unicode=use_unicode)
    pdf.add_page()
    pdf.set_fill_color(10, 14, 26)
    pdf.rect(0, 0, 210, 32, style="F")
    pdf.set_fill_color(255, 92, 108)
    pdf.rect(0, 32, 210, 1.5, style="F")
    pdf.set_xy(10, 8)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font(pdf.font_name, "B", 15)
    pdf.cell(0, 8, pdf.t("Dossier de signalement de téléphone"))
    pdf.set_xy(10, 18)
    pdf.set_text_color(190, 205, 232)
    pdf.set_font(pdf.font_name, "", 8.5)
    generated = datetime.datetime.now(tz=datetime.timezone.utc).strftime("%d/%m/%Y %H:%M:%S UTC")
    pdf.cell(0, 5, pdf.t(f"Généré le {generated} · Référence du signalement : #{report.get('id', '—')}"))

    pdf.set_xy(10, 41)
    _section_title(pdf, "1. Informations déclarées par le demandeur")
    _field(pdf, "Nom", report.get("full_name"))
    _field(pdf, "Téléphone de contact", report.get("phone"))
    _field(pdf, "E-mail", report.get("email"))
    _field(pdf, "Marque / modèle", report.get("brand_model"))
    _field(pdf, "Couleur", report.get("color"))
    _field(pdf, "IMEI déclaré", report.get("imei"))
    _field(pdf, "Date / heure approximative", report.get("stolen_at"))
    _field(pdf, "Lieu déclaré", report.get("place"))
    sim = {"oui": "Oui", "non": "Non", "inconnu": "Inconnu"}.get(report.get("has_sim"), "Inconnu")
    _field(pdf, "SIM / e-SIM", sim)
    _field(pdf, "Reçu par DSK le", _fmt_sec_utc(report.get("created_at")))

    state_labels = {
        "non_verifie": "Déclaration reçue — non vérifiée",
        "documents_examines": "Documents examinés par DSK — pas une validation officielle",
        "conteste": "Contestation enregistrée",
        "retire": "Retiré du registre public",
    }
    _field(pdf, "État du dossier IMEI", state_labels.get(report.get("imei_status"), "Déclaration reçue — non vérifiée"))
    if report.get("notes"):
        _field(pdf, "Circonstances déclarées", report.get("notes"))

    _section_title(pdf, "2. Modèle de demande à remettre à l'opérateur / aux autorités")
    pdf.set_font(pdf.font_name, "", 8.5)
    pdf.set_text_color(25, 35, 55)
    pdf.multi_cell(
        0,
        5,
        pdf.t(
            "À l'attention du service compétent de l'opérateur télécom / de l'autorité de police\n"
            "Objet : demande d'examen et, si les règles applicables le permettent, de blocage de l'IMEI indiqué ci-dessus.\n\n"
            "Je soussigné(e), demande que les informations et justificatifs joints soient examinés afin de vérifier "
            "la propriété de l'appareil et le signalement du vol. Si les conditions légales et techniques sont réunies, "
            "je sollicite le blocage de l'IMEI auprès des réseaux concernés. Je comprends que cette demande ne bloque "
            "pas automatiquement l'appareil et qu'elle doit être déposée directement auprès de l'opérateur ou de l'autorité."
        ),
    )
    pdf.ln(3)
    _field(pdf, "Opérateur / agence", "____________________________________________________________")
    _field(pdf, "N° de plainte / référence officielle", "____________________________________________________________")
    _field(pdf, "Pièces à joindre", "Pièce d'identité, preuve d'achat ou de propriété, emballage mentionnant l'IMEI et copie du dépôt de plainte (selon les exigences locales).")
    pdf.ln(5)
    pdf.set_font(pdf.font_name, "", 8.5)
    pdf.cell(85, 7, pdf.t("Date : ______________________________"))
    pdf.cell(0, 7, pdf.t("Signature : ______________________________"))

    pdf.ln(5)
    pdf.set_font(pdf.font_name, "B", 8)
    pdf.set_text_color(120, 72, 18)
    pdf.multi_cell(
        0,
        4.5,
        pdf.t(
            "Important : le contenu de la première partie provient d'une déclaration faite à Bouclier Anti-Vol. "
            "L'IMEI n'est pas vérifié par les opérateurs, la Police ou le S.I.C. via ce service. Ce document n'est "
            "pas un procès-verbal, une plainte officielle ou une décision de blocage. Ne confrontez pas un suspect seul."
        ),
    )
    _add_certificate_page(pdf, certificate)
    return bytes(pdf.output())
