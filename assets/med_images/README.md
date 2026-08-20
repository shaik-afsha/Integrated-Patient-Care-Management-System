# Medicine photos

The 12 real product photos you supplied live here, named to match the
seeded catalog (lowercase, spaces → underscores — extension doesn't matter,
the loader ignores it and matches by name only):

| File | Medicine |
|---|---|
| `amlodipine.jpg` | Amlodipine 5 mg |
| `amoxicillin.jpg` | Amoxicillin 500 mg |
| `atorvastatin.jpg` | Atorvastatin 20 mg |
| `clopidogrel.jpg` | Clopidogrel 75 mg |
| `cough_syrup.jpg` | Cough Syrup 100 ml |
| `hydrocortisone.jpg` | Hydrocortisone 1% |
| `insulin_glargine.jpg` | Insulin Glargine 100 IU/ml |
| `latanoprost.jpg` | Latanoprost 0.005% |
| `levothyroxine.jpg` | Levothyroxine 50 mcg |
| `metformin.jpg` | Metformin 500 mg |
| `paracetamol.jpg` | Paracetamol 500 mg |
| `sertraline.jpg` | Sertraline 50 mg |

## How they get loaded

`seed_data.py` loads every file in this folder into the database
automatically (downscaled + stored as a blob on the matching `Medicine` row,
via `pharmacy_service.set_photo`) every time it runs — including on a plain
`python seed_data.py` for a fresh install.

If you've already seeded your catalog and just want to (re)apply these
photos without touching anything else:

```bash
python seed_data.py --med-images
```

To add a photo for a *new* medicine later: drop a file here named after the
medicine (lowercase, spaces → underscores) and re-run either command above.
Prefer the UI instead? Admin Console → Pharmacy → each medicine card has a
**📷 Photo** expander with its own uploader — that does the same thing,
one medicine at a time, no files or reseeding needed.
