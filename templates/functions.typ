#let quotation(body) = block(
  stroke: (
    "left": stroke(paint: rgb("ee82ee"), thickness: 2pt),
  ),
  inset: ("top": 5pt, "bottom": 5pt, "left": 10pt, "right": 5pt),
  outset: ("top": 5pt, "bottom": 5pt),
  above: 1.5em,
  below: 1.5em,
  fill: rgb("#ee82ee30"),
)[
  #body
]

#let version = "0.1"

//#let title = ""

//#let subject = ""
