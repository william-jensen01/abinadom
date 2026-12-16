"""The 17 Teachings of Presidents of the Church manuals, as the Church study site names them.

BOOKS: the book slugs (`/manual/<slug>`) in the order of the presidents; PRESIDENTS: each book's president. The collection page lists them; a
book it lists that is not here, or one here it no longer lists, fails scripts/fetch_teachings.py: add the new book
here and fetch again.
"""
LANG = "eng"
COLLECTION_URI = "/books-and-lessons/teachings-of-presidents"
# book slug → the president as the book names him (in "Teachings of <P>", "From the Life of <P>")
PRESIDENTS = {
    "teachings-joseph-smith": "Joseph Smith",
    "teachings-brigham-young": "Brigham Young",
    "teachings-john-taylor": "John Taylor",
    "teachings-wilford-woodruff": "Wilford Woodruff",
    "teachings-of-presidents-of-the-church-lorenzo-snow": "Lorenzo Snow",
    "teachings-joseph-f-smith": "Joseph F. Smith",
    "teachings-heber-j-grant": "Heber J. Grant",
    "teachings-george-albert-smith": "George Albert Smith",
    "teachings-david-o-mckay": "David O. McKay",
    "teachings-of-presidents-of-the-church-joseph-fielding-smith": "Joseph Fielding Smith",
    "teachings-harold-b-lee": "Harold B. Lee",
    "teachings-spencer-w-kimball": "Spencer W. Kimball",
    "teachings-of-presidents-of-the-church-ezra-taft-benson": "Ezra Taft Benson",
    "teachings-of-presidents-of-the-church-howard-w-hunter": "Howard W. Hunter",
    "teachings-of-presidents-of-the-church-gordon-b-hinckley": "Gordon B. Hinckley",
    "teachings-of-presidents-of-the-church-thomas-s-monson": "Thomas S. Monson",
    "teachings-of-presidents-of-the-church-russell-m-nelson": "Russell M. Nelson",
}
BOOKS = tuple(PRESIDENTS)
