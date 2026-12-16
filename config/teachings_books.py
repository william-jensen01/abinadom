"""The 17 Teachings of Presidents of the Church manuals, as the Church study site names them.

BOOKS: the book slugs (`/manual/<slug>`) in the order of the presidents. The collection page lists them; a
book it lists that is not here, or one here it no longer lists, fails scripts/fetch_teachings.py: add the new book
here and fetch again.
"""
LANG = "eng"
COLLECTION_URI = "/books-and-lessons/teachings-of-presidents"
BOOKS = (
    "teachings-joseph-smith",
    "teachings-brigham-young",
    "teachings-john-taylor",
    "teachings-wilford-woodruff",
    "teachings-of-presidents-of-the-church-lorenzo-snow",
    "teachings-joseph-f-smith",
    "teachings-heber-j-grant",
    "teachings-george-albert-smith",
    "teachings-david-o-mckay",
    "teachings-of-presidents-of-the-church-joseph-fielding-smith",
    "teachings-harold-b-lee",
    "teachings-spencer-w-kimball",
    "teachings-of-presidents-of-the-church-ezra-taft-benson",
    "teachings-of-presidents-of-the-church-howard-w-hunter",
    "teachings-of-presidents-of-the-church-gordon-b-hinckley",
    "teachings-of-presidents-of-the-church-thomas-s-monson",
    "teachings-of-presidents-of-the-church-russell-m-nelson",
)
