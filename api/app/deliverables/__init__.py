"""Livrables documentaires : modèles (DAT, DEX, retour arrière, fiche de changement…) remplis
depuis l'intervention, puis sortis en PDF ou en Word.

- builtin.py : les modèles fournis, en français et en anglais ;
- context.py : ce que l'intervention met à disposition des champs {{…}} ;
- render.py : le modèle rempli puis découpé en blocs (Markdown simple) ;
- out_pdf.py, out_docx.py : les deux sorties, avec le thème d'export.
"""

LABELS = {
    "fr": {
        "document": "Document",
        "intervention": "Intervention",
        "version": "Version",
        "status": "Statut",
        "date": "Date",
        "author": "Auteur",
        "page": "Page",
        "empty": "Rien à afficher pour l'instant.",
    },
    "en": {
        "document": "Document",
        "intervention": "Intervention",
        "version": "Version",
        "status": "Status",
        "date": "Date",
        "author": "Author",
        "page": "Page",
        "empty": "Nothing to show yet.",
    },
}
