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

# Links whose address the Church points elsewhere than the words it shows: (page URI, the link's words, its href) →
# (what differs, the references to store: those of its address). Each was read by hand on the page.
# scripts/build_teachings.py lists them; any other such link, or one of these stored otherwise, fails the build.
LINKS_UNLIKE_PRINT = {
    ("/manual/teachings-george-albert-smith/chapter-15", "Joel 2:27–28",
     "/scriptures/ot/joel/2?lang=eng&id=p27#p27"): ("the link marks verse 27 only", ["Joel 2:27"]),
    ("/manual/teachings-george-albert-smith/chapter-21", "Alma 20:1–27",
     "/scriptures/nt/john/8?lang=eng&id=p2-p11#p2"): (
        "the link opens John 8:2–11, another example of kindness", ["John 8:2–11"]),
    ("/manual/teachings-of-presidents-of-the-church-joseph-fielding-smith/"
     "chapter-26-preparing-for-the-coming-of-our-lord", "Joseph Smith—Matthew 1",
     "/scriptures/pgp/js-m/1?lang=eng&id=p1#p1"): (
         "the chapter is printed, the link marks its verse 1", ["JS—M 1:1"]),
    ("/manual/teachings-of-presidents-of-the-church-gordon-b-hinckley/"
     "chapter-24-the-atonement-of-jesus-christ-vast-in-its-reach-intimate-in-its-effect", "Isaiah 53",
     "/scriptures/ot/isa/53?lang=eng&id=p11#p11"): (
         "the chapter is printed, the link marks its verse 11", ["Isa. 53:11"]),
    ("/manual/teachings-of-presidents-of-the-church-russell-m-nelson/22-priesthood-authority", "27:7–8, 12",
     "/scriptures/dc-testament/dc/27?lang=eng&id=p7-p8#p7"): (
         "the link marks verses 7–8 and leaves out 12", ["D&C 27:7–8"]),
}
