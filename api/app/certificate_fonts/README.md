# Fonts for the certificate PDF

The same two typefaces as the web app (web/src/tokens.css), as fixed-weight TTF files, because the PDF library
embeds TrueType fonts and the web packages only ship WOFF2:

- Bricolage Grotesque (headlines, labels): ExtraBold 800 and SemiBold 600
- Source Serif 4 (body text): Regular, SemiBold and Italic

Made from the Google Fonts variable fonts with fontTools (`varLib.instancer`, then subset to Latin and Latin
Extended-A to keep them small). Both are under the SIL Open Font License 1.1, which allows embedding and
redistribution: see OFL-BricolageGrotesque.txt and OFL-SourceSerif4.txt.
