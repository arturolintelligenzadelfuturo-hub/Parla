package ca.arturo.parla

import java.io.File

/**
 * Personal vocabulary, the same file format as the desktop (~/.config/parla/vocabolario.txt):
 *
 *     # comment
 *     Montréal                <- a word or name (kept for reference: Parakeet takes no prompt)
 *     parla piano => Parlà    <- whatever is heard on the left becomes the right
 *
 * The fixes run after the transcription. The file can be copied from the computer as is.
 */
class Vocab(private val file: File) {
    var words: List<String> = emptyList()
        private set
    var fixes: List<Pair<String, String>> = emptyList()
        private set
    private var stamp: Long = -1

    fun ensureFile(): File {
        if (!file.exists()) {
            file.parentFile?.mkdirs()
            file.writeText(TEMPLATE)
        }
        return file
    }

    fun read(): String = if (file.exists()) file.readText() else TEMPLATE

    fun write(text: String) {
        file.parentFile?.mkdirs()
        file.writeText(if (text.endsWith("\n")) text else text + "\n")
        stamp = -1
    }

    /** Reloads the file when it changed. */
    fun refresh() {
        val now = if (file.exists()) file.lastModified() + file.length() else -2
        if (now != stamp) {
            val (w, f) = parse(if (file.exists()) file.readText() else "")
            words = w
            fixes = f
            stamp = now
        }
    }

    fun apply(text: String): String {
        refresh()
        return applyFixes(text, fixes)
    }

    companion object {
        const val FILE_NAME = "vocabolario.txt"

        val TEMPLATE = """
            |# Parlà Reload — vocabolario personale / vocabulaire personnel
            |#
            |# 🇮🇹 Una parola o un nome per riga: Parlà Reload li riconoscerà meglio.
            |#     "sbagliato => corretto" corregge automaticamente il testo dettato.
            |# 🇫🇷 Un mot ou un nom par ligne : Parlà Reload les reconnaîtra mieux.
            |#     « faux => correct » corrige automatiquement le texte dicté.
            |#
            |# Esempi / Exemples (togli il # per attivarli / enlève le # pour les activer):
            |# Vancouver
            |# Okta
            |# Jamf
            |# parla piano => Parlà
            |""".trimMargin()

        fun parse(text: String): Pair<List<String>, List<Pair<String, String>>> {
            val words = LinkedHashSet<String>()
            val fixes = ArrayList<Pair<String, String>>()
            for (raw in text.lines()) {
                val line = if (raw.trimStart().startsWith("#")) "" else raw.substringBefore("#").trim()
                if (line.isEmpty()) continue
                if ("=>" in line) {
                    val wrong = line.substringBefore("=>").trim()
                    val right = line.substringAfter("=>").trim()
                    if (wrong.isNotEmpty() && right.isNotEmpty()) {
                        fixes.add(wrong to right)
                        words.add(right)
                    }
                } else {
                    words.add(line)
                }
            }
            return words.toList() to fixes
        }

        fun applyFixes(text: String, fixes: List<Pair<String, String>>): String {
            var out = text
            for ((wrong, right) in fixes) {
                val pattern = Regex("(?<!\\w)" + Regex.escape(wrong) + "(?!\\w)", RegexOption.IGNORE_CASE)
                out = pattern.replace(out) { right }
            }
            return out
        }
    }
}
