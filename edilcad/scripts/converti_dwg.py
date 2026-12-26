#!/usr/bin/env python3
"""Converte un DWG in DXF senza toccare l'originale.

    python3 converti_dwg.py disegno.dwg [uscita.dxf]

Prova, nell'ordine: LibreDWG per Node (scaricato da npm la prima volta), dwg2dxf, ODA File Converter.
Se un CAD è collegato via MCP, aprire il DWG e salvarlo in DXF da lì va altrettanto bene.
"""
import os
import shutil
import subprocess
import sys
import tempfile

PACCHETTO = "@mlightcad/libredwg-web@0.10.1"  # GPL-3.0; versione provata su DWG reali
NODE = """import {LibreDwg} from '@mlightcad/libredwg-web';import fs from 'fs';
const l=await LibreDwg.create();const b=fs.readFileSync(process.argv[2]);
const r=l.dwg_write_dxf(b.buffer.slice(b.byteOffset,b.byteOffset+b.length));
if(!r)process.exit(3);fs.writeFileSync(process.argv[3],r);
"""


def esegui(*c, **k):
    try:
        return subprocess.run(c, capture_output=True, text=True, timeout=300, **k).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def con_node(dwg, dxf):
    node, npm = shutil.which("node"), shutil.which("npm")
    if not node or not npm:
        return False
    casa = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "edilcad", PACCHETTO.rsplit("@", 1)[1])
    if not os.path.isdir(os.path.join(casa, "node_modules", "@mlightcad")):
        os.makedirs(casa, exist_ok=True)
        with open(os.path.join(casa, "package.json"), "w") as f:
            f.write('{"private": true}')
        if not esegui(npm, "install", "--ignore-scripts", "--no-audit", "--no-fund", PACCHETTO, cwd=casa):
            return False
    with open(os.path.join(casa, "converti.mjs"), "w") as f:
        f.write(NODE)
    return esegui(node, os.path.join(casa, "converti.mjs"), dwg, dxf)


def con_dwg2dxf(dwg, dxf):
    p = shutil.which("dwg2dxf")
    return bool(p) and esegui(p, "-y", "-o", dxf, dwg)


def con_oda(dwg, dxf):
    try:
        from ezdxf.addons import odafc
        if not odafc.is_installed():
            return False
        odafc.convert(dwg, dxf)
        return True
    except Exception:  # il convertitore è esterno: qualunque errore vuol dire "prova il prossimo"
        return False


def converti(dwg, dxf=None):
    """Restituisce (percorso del DXF, nome del convertitore). Esce con un messaggio se nessuno funziona."""
    import ezdxf
    dwg = os.path.abspath(dwg)
    with open(dwg, "rb") as f:
        if f.read(4) != b"AC10":
            sys.exit(f"{os.path.basename(dwg)} non è un DWG")
    dxf = os.path.abspath(dxf or os.path.join(tempfile.mkdtemp(prefix="edilcad-"), os.path.splitext(os.path.basename(dwg))[0] + ".dxf"))
    for nome, prova in (("LibreDWG per Node", con_node), ("dwg2dxf", con_dwg2dxf), ("ODA File Converter", con_oda)):
        if os.path.exists(dxf):
            os.remove(dxf)
        if not prova(dwg, dxf) or not os.path.exists(dxf):
            continue
        try:
            # Un file scritto male è peggio di nessun file: si accetta solo se si rilegge e contiene oggetti.
            if len(ezdxf.readfile(dxf).modelspace()):
                return dxf, nome
        except (ezdxf.DXFError, OSError, ValueError):
            pass
    sys.exit("DWG non convertito. Tre strade: aprirlo in un CAD collegato via MCP e salvarlo in DXF; installare Node.js e riprovare; "
             "chiedere all'utente di esportare in DXF dal suo programma.")


def main():
    if len(sys.argv) not in (2, 3) or sys.argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    if len(sys.argv) == 3 and os.path.exists(sys.argv[2]):
        sys.exit("il file di uscita esiste già: scegliere un altro nome")
    dxf, nome = converti(*sys.argv[1:])
    import ezdxf
    print(f"{dxf}\nConvertito con {nome}: {len(ezdxf.readfile(dxf).modelspace())} oggetti. Confrontarlo a vista con l'originale.")


if __name__ == "__main__":
    main()
