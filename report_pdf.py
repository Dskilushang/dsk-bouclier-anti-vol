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


def build_device_pdf(device, locations, photos, uploads_dir, max_photos=20):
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

    return bytes(pdf.output())
