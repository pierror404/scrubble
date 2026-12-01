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

#let qa(question, answer, n: none) = {
  block(
    fill: rgb("#E8F0FE"),
    radius: 6pt,
    inset: 10pt,
    width: 100%,
    below: 5pt,
  )[
    #text(fill: rgb("#2563EB"), weight: "bold", size: 9pt)[
      #if n != none [DOMANDA #n] else [DOMANDA]
    ]
    #v(4pt)
    #question
  ]

  block(
    fill: rgb("#E8F5EC"),
    radius: 6pt,
    inset: 10pt,
    width: 100%,
    below: 10pt,
  )[
    #text(fill: rgb("#15803D"), weight: "bold", size: 9pt)[RISPOSTA]
    #v(4pt)
    #answer
  ]
}

//#let title = ""

//#let subject = ""
