"""
Disegna le icone della pagina: un biglietto chiaro su fondo rosso, con tre punti di sospensione
(«Magari un'altra volta…» e i tre del trio). Serve una volta sola, sul computer, con Pillow:
    py -3.12 strumenti/icone.py
Il fondo copre tutto il quadrato e il disegno sta nel cerchio centrale, così Android può
ritagliarla tonda o a goccia senza tagliare il biglietto.
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROSSO = (158, 31, 43)
CARTA = (246, 242, 236)
GRANDE = 2048  # si disegna grande e si rimpicciolisce: i bordi vengono morbidi
CARTELLA = Path(__file__).resolve().parent.parent / "docs"


def disegna() -> Image.Image:
    img = Image.new("RGB", (GRANDE, GRANDE), ROSSO)
    d = ImageDraw.Draw(img)
    larghezza, altezza = int(GRANDE * 0.64), int(GRANDE * 0.40)
    x0, y0 = (GRANDE - larghezza) // 2, (GRANDE - altezza) // 2
    x1, y1 = x0 + larghezza, y0 + altezza
    d.rounded_rectangle((x0, y0, x1, y1), radius=int(GRANDE * 0.035), fill=CARTA)
    centro_y = (y0 + y1) // 2
    # lo strappo: due tacche sopra e sotto e la linea tratteggiata fra le due
    xs = x0 + int(larghezza * 0.30)
    tacca = int(GRANDE * 0.040)
    for cy in (y0, y1):
        d.ellipse((xs - tacca, cy - tacca, xs + tacca, cy + tacca), fill=ROSSO)
    spessore = int(GRANDE * 0.012)
    passo = int(GRANDE * 0.034)
    y = y0 + tacca + int(GRANDE * 0.02)
    while y + passo // 2 <= y1 - tacca - int(GRANDE * 0.02):
        d.rounded_rectangle((xs - spessore // 2, y, xs + spessore // 2, y + passo // 2),
                            radius=spessore // 2, fill=ROSSO)
        y += passo
    # tre punti di sospensione al centro della parte grande del biglietto
    raggio = int(GRANDE * 0.036)
    centro_x = (xs + x1) // 2
    for scarto in (-1, 0, 1):
        cx = centro_x + scarto * int(GRANDE * 0.105)
        d.ellipse((cx - raggio, centro_y - raggio, cx + raggio, centro_y + raggio), fill=ROSSO)
    return img


def main() -> None:
    grande = disegna()
    for lato, nome in ((512, "icona-512.png"), (192, "icona-192.png"), (180, "icona-180.png")):
        grande.resize((lato, lato), Image.LANCZOS).save(CARTELLA / nome, optimize=True)
        print("scritta", nome)


if __name__ == "__main__":
    main()
