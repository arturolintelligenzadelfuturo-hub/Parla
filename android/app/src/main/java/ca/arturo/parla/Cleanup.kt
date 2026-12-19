package ca.arturo.parla

/**
 * Text cleanup for Italian and French dictation: the same rules as the desktop
 * (src/parla/cleanup.py), ported line by line. The unit test CleanupParityTest checks
 * the result against the desktop on a few hundred phrases.
 *
 *  - removes hesitation sounds (ehm, uhm / euh, heu, hum)
 *  - removes stutters ("il il" -> "il"), keeping legit doubles ("nous nous")
 *  - spoken punctuation ("virgola", "point d'interrogation", "vai a capo", "à la ligne"...)
 *  - spacing and capitalisation
 *  - French typography (narrow no-break space before ; : ! ? and inside « »), Québec rules for "qc"
 */
object Cleanup {
    const val NNBSP = "\u202f"
    private const val NBSP = "\u00a0"

    // Android's regex engine (ICU) always treats \w \d \s \b as Unicode, like Python 3, and refuses
    // the (?U) flag; a desktop JVM (unit tests) needs (?U) to behave the same.
    private val UNICODE_FLAG = if (System.getProperty("java.vm.name").orEmpty().contains("Dalvik", true)) "" else "(?U)"

    /** Regex with Python 3 semantics: Unicode \w \d \s \b, optionally case-insensitive. */
    internal fun rx(pattern: String, ignoreCase: Boolean = false): Regex =
        if (ignoreCase) Regex(UNICODE_FLAG + pattern, RegexOption.IGNORE_CASE) else Regex(UNICODE_FLAG + pattern)

    private val FILLERS = mapOf(
        "it" to listOf("ehm+", "uhm+", "ehh+", "ahm+", "mh+", "mm+h*", "hmm+"),
        "fr" to listOf("euh+", "heu+", "hum+", "hmm+", "mm+h*", "ben euh"),
        "en" to listOf("uh+", "um+", "erm+", "hmm+", "mm+h*"),
    )

    private val DOUBLE_OK = setOf("nous", "vous", "che", "là", "si", "sì", "no", "très", "molto", "pian", "piano", "via")

    private val SPOKEN = mapOf(
        "it" to listOf(
            "punto\\s+e\\s+a\\s+capo|punto\\s+a\\s+capo" to ".\n",
            "nuovo\\s+paragrafo" to "\n\n",
            "vai\\s+a\\s+capo|nuova\\s+riga|a\\s+capo\\s+riga" to "\n",
            "punto\\s+e\\s+virgola" to ";",
            "punto\\s+interrogativo" to "?",
            "punto\\s+esclamativo" to "!",
            "puntini\\s+(?:di\\s+)?sospensione" to "…",
            "(?:apri|aperta)\\s+parentesi" to " (",
            "(?:chiudi|chiusa)\\s+parentesi" to ") ",
            "(?:apri|aperte)\\s+virgolette" to " «",
            "(?:chiudi|chiuse)\\s+virgolette" to "» ",
            "simbolo\\s+due\\s+punti" to ":",
            "punto\\s+fermo" to ".",
            "virgola" to ",",
        ),
        "fr" to listOf(
            "nouveau\\s+paragraphe" to "\n\n",
            "point(?:\\s+final)?\\s*,?\\s+(?:retour\\s+)?à\\s+la\\s+ligne" to ".\n",
            "(?:retour\\s+)?à\\s+la\\s+ligne|nouvelle\\s+ligne" to "\n",
            "point[\\s-]virgule" to ";",
            "point\\s+d['’]\\s?interrogation" to "?",
            "point\\s+d['’]\\s?exclamation" to "!",
            "points\\s+de\\s+suspension" to "…",
            "deux-points" to ":",
            "(?:ouvre[rz]?|ouvrez)\\s+(?:la\\s+)?parenthèse" to " (",
            "(?:ferme[rz]?|fermez)\\s+(?:la\\s+)?parenthèse" to ") ",
            "(?:ouvre[rz]?|ouvrez)\\s+(?:les\\s+)?guillemets" to " «",
            "(?:ferme[rz]?|fermez)\\s+(?:les\\s+)?guillemets" to "» ",
            "point\\s+final" to ".",
            "virgule" to ",",
        ),
        "en" to listOf(
            "new\\s+paragraph" to "\n\n",
            "new\\s+line" to "\n",
            "question\\s+mark" to "?",
            "exclamation\\s+(?:mark|point)" to "!",
            "semicolon" to ";",
            "full\\s+stop" to ".",
            "comma" to ",",
        ),
    )

    // Bare "punto"/"point"/"period" is a full stop only at the very end, and not after an article.
    private val TRAILING_POINT = mapOf("it" to "punto", "fr" to "point", "en" to "period")
    private val NOT_BEFORE_POINT = mapOf(
        "it" to setOf("il", "un", "al", "del", "nel", "sul", "dal", "col", "quel", "questo", "quello", "buon",
            "ogni", "stesso", "mio", "tuo", "suo", "nostro", "vostro", "loro", "che", "quale", "primo",
            "secondo", "ultimo", "terzo", "altro", "nuovo", "unico", "certo", "preciso", "esatto", "punto"),
        "fr" to setOf("le", "un", "au", "du", "ce", "mon", "ton", "son", "notre", "votre", "leur", "quel", "chaque",
            "même", "premier", "dernier", "second", "deuxième", "troisième", "autre", "bon", "seul",
            "en", "à", "de", "point"),
        "en" to setOf("the", "a", "that", "this", "each", "every", "trial", "time", "waiting", "grace", "first",
            "second", "last", "my", "your", "his", "her", "our", "their"),
    )

    private const val PUNCT_AROUND = "[ \\t,.;:]*"
    private const val SPACE = "[ \\t]*"
    private val EATS_BEFORE = ",.;:?!…)»".toSet()

    // Compiled once.
    private val fillerRx = HashMap<String, Regex>()
    private val spokenRx = HashMap<String, List<Pair<Regex, String>>>()
    private val stutterRx = rx("\\b(\\w+)(?:[\\s,]+\\1\\b)+", ignoreCase = true)
    private val apostrophe = rx("['’]")
    private val wordRx = rx("[\\w'’]+")

    private fun removeFillers(text: String, lang: String): String {
        val words = (FILLERS[lang] ?: emptyList()) +
            (if (lang == "auto") FILLERS.getValue("it") + FILLERS.getValue("fr") else emptyList())
        if (words.isEmpty()) return text
        val pattern = fillerRx.getOrPut(lang) {
            rx("(?<![\\w'’])(?:" + words.joinToString("|") + ")(?![\\w'’])[,.…]*", ignoreCase = true)
        }
        return pattern.replace(text, " ")
    }

    private fun removeStutters(text: String): String = stutterRx.replace(text) { m ->
        val word = m.groupValues[1]
        if (word.lowercase() in DOUBLE_OK) m.value else word
    }

    private fun spokenPunctuation(text: String, lang: String): String {
        var out = text
        val langs = if (lang == "auto") listOf("it", "fr") else listOf(lang)
        for (code in langs) {
            val rules = spokenRx.getOrPut(code) {
                (SPOKEN[code] ?: emptyList()).map { (phrase, symbol) ->
                    // Commands absorb the commas the engine puts around them ("Ciao, virgola, come");
                    // opening brackets and newlines keep the punctuation before them.
                    val first = symbol.trim().firstOrNull()
                    val before = if (first != null && first in EATS_BEFORE) PUNCT_AROUND else SPACE
                    rx(before + "(?<![\\w])(?:" + phrase + ")(?![\\w])" + PUNCT_AROUND, ignoreCase = true) to symbol
                }
            }
            for ((pattern, symbol) in rules) {
                val rep = symbol + if (symbol.endsWith("\n") || symbol.endsWith(" ")) "" else " "
                out = pattern.replace(out) { rep }
            }
            TRAILING_POINT[code]?.let { out = trailingPoint(out, it, NOT_BEFORE_POINT[code] ?: emptySet()) }
        }
        return out
    }

    /** Spoken full stop at the very end ("ci vediamo domani punto"), unless "punto" is a noun there. */
    private fun trailingPoint(text: String, word: String, notAfter: Set<String>): String {
        val m = rx("[\\s,]*(?<![\\w'’])$word[\\s.,]*$", ignoreCase = true).find(text) ?: return text
        val before = wordRx.findAll(text.substring(0, m.range.first)).map { it.value }.toList()
        var prev = before.lastOrNull()?.lowercase() ?: ""
        if (prev !in notAfter) prev = apostrophe.split(prev).last()       // "dell'ultimo" -> "ultimo"
        if (prev in notAfter ||
            (prev.isNotEmpty() && apostrophe.split(before.last().lowercase()).first() in setOf("l", "d", "qu"))
        ) return text                                                      // "il punto", "l'ultimo punto"
        return text.substring(0, m.range.first) + "."
    }

    private val tidyRules: List<Pair<Regex, String>> = listOf(
        rx("[ \\t\u00a0]+") to " ",
        rx(" *\\n *") to "\n",
        rx(" +([,.;:!?…)»])") to "$1",
        rx("([(«]) +") to "$1",
        rx("[,;:]+\\s*([.!?…])") to "$1",
        rx("([.!?])\\s*[,;]") to "$1",
        rx(",(\\s*,)+") to ",",
        rx("(?<!\\.)\\.\\.(?!\\.)") to ".",
        rx("([.!?])\\1+") to "$1",
        rx("^[\\s,;:.]+") to "",
        rx("\\n[ ,;:.]+") to "\n",
        rx("([,;:!?…)»])(?=[^\\s\\d,.;:!?…)»\"'’/])") to "$1 ",
        rx("(?<=[a-zà-ÿ])\\.(?=[A-ZÀ-Ý])") to ". ",
    )

    private fun tidy(text: String): String {
        var out = text
        for ((pattern, rep) in tidyRules) out = pattern.replace(out, rep)
        return out.trim(' ')
    }

    private val capRules = listOf(
        rx("^(\\s*[«(\"]?)(\\w)"),
        rx("([.!?…]\\s+[«(\"]?)(\\w)"),
        rx("(\\n\\s*[«(\"]?)(\\w)"),
    )

    private fun capitalise(text: String): String {
        var out = text
        for (pattern in capRules) {
            out = pattern.replace(out) { m -> m.groupValues[1] + m.groupValues[2].uppercase() }
        }
        return out
    }

    private val frRules = listOf(
        rx("[ \u00a0\u202f]*([;:!?»])") to "$NNBSP$1",
        rx("«[ \u00a0\u202f]*") to "«$NNBSP",
        rx("(\\d)$NNBSP:(\\d)") to "$1:$2",           // times like 10:30
        rx("(\\w)$NNBSP://") to "$1://",              // http://
    )

    /** Narrow no-break space before ; : ! ? and inside « » (French rules). */
    fun frenchTypography(text: String): String {
        var out = text
        for ((pattern, rep) in frRules) out = pattern.replace(out, rep)
        return out.replace("\n" + NNBSP, "\n").trimStart(NNBSP[0])
    }

    private val qcRules = listOf(
        rx("[ \u00a0\u202f]+([;!?])") to "$1",
        rx("[ \u00a0\u202f]*:") to "$NBSP:",
        rx("[ \u00a0\u202f]*»") to "$NBSP»",
        rx("«[ \u00a0\u202f]*") to "«$NBSP",
        rx("(\\d)$NBSP:(\\d)") to "$1:$2",
        rx("(\\w)$NBSP://") to "$1://",
    )

    /** Québec rules (OQLF): no space before ; ! ?, no-break space before : and inside « ». */
    fun quebecTypography(text: String): String {
        var out = text
        for ((pattern, rep) in qcRules) out = pattern.replace(out, rep)
        return out.replace("\n" + NBSP, "\n").trimStart(NBSP[0])
    }

    fun typography(text: String, lang: String): String = when (lang) {
        "qc" -> quebecTypography(text)
        "fr" -> frenchTypography(text)
        else -> text
    }

    /** Rule-based cleanup. [language] is "it", "fr", "qc", "en" or "auto". */
    fun clean(
        text: String,
        language: String = "it",
        spokenPunctuation: Boolean = true,
        frenchSpacing: Boolean = true,
    ): String {
        if (text.isBlank()) return ""
        val variant = language
        val lang = if (language == "qc") "fr" else language
        var out = if (lang != "fr") text.replace("’", "'") else text
        out = removeFillers(out, lang)
        out = removeStutters(out)
        if (spokenPunctuation) out = spokenPunctuation(out, lang)
        out = tidy(out)
        out = capitalise(out)
        if (frenchSpacing) out = typography(out, variant)
        return out
    }
}
