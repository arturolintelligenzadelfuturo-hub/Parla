package ca.arturo.parla

import kotlin.math.pow

/**
 * Simple automatic meeting summary, on the phone and offline: the desktop's extractive summary
 * (meeting.extractive_summary) ported as is. It picks the most telling sentences, and the
 * sentences that sound like decisions or things to do.
 */
object Summary {
    data class Result(val summary: List<String>, val decisions: List<String>, val actions: List<String>)

    private val STOPWORDS = mapOf(
        "it" to ("il lo la i gli le un uno una di a da in con su per tra fra e ed o ma che chi non si " +
            "è sono era sei ho hai ha abbiamo avete hanno mi ti ci vi del della dei delle al alla ai " +
            "alle nel nella nei col come anche più poi quindi però questo questa quello quella cosa " +
            "allora già ancora molto tutto tutti fare fatto essere stato sì no ok va bene").split(" ").toSet(),
        "fr" to ("le la les un une des de du d l à au aux en et ou mais que qui ne pas se ce c est sont " +
            "était ai as a avons avez ont je tu il elle on nous vous ils elles me te leur dans sur " +
            "pour par avec plus donc alors aussi très tout tous cette ces cela ça fait faire être " +
            "été oui non bon voilà bien").split(" ").toSet(),
        "en" to ("the a an of to in on for and or but that this it is are was were be been have has had " +
            "i you he she we they with as at by from so then just very all ok yes no").split(" ").toSet(),
    )

    private val ACTIONS = mapOf(
        "it" to "\\b(dobbiamo|devo|devi|deve|dovete|devono|bisogna|occorre|serve che|entro|" +
            "si occupa|me ne occupo|te ne occupi|se ne occupa|mando|manda|mandare|" +
            "preparo|prepara|prossimo passo|da fare|scadenza|ricordati|ricordiamoci)\\b",
        "fr" to "\\b(il faut|on doit|nous devons|je dois|tu dois|il doit|elle doit|vous devez|" +
            "d'ici|avant le|je m'en occupe|s'en occupe|t'en occupes|va envoyer|j'envoie|" +
            "envoyer|préparer|prochaine étape|à faire|échéance|n'oublie pas|deadline)\\b",
        "en" to "\\b(we need to|i need to|needs to|must|will send|by (monday|tuesday|wednesday|" +
            "thursday|friday|next week|tomorrow)|next step|to do|action item|deadline|i'll)\\b",
    )

    private val DECISIONS = mapOf(
        "it" to "\\b(abbiamo deciso|decidiamo|si è deciso|è deciso|deciso di|siamo d'accordo|" +
            "approvato|confermato|scegliamo|andiamo con|la decisione)\\b",
        "fr" to "\\b(on a décidé|nous avons décidé|c'est décidé|décidé de|on est d'accord|" +
            "validé|approuvé|confirmé|on part sur|on choisit|la décision)\\b",
        "en" to "\\b(we decided|decided to|agreed|approved|confirmed|we'll go with|the decision)\\b",
    )

    private val splitRx = Cleanup.rx("(?<=[.!?…])\\s+|\\n+")
    private val wordRx = Cleanup.rx("[\\wà-ÿ']+")

    fun splitSentences(text: String): List<String> =
        splitRx.split(text).map { it.trim() }.filter { it.length > 3 }

    /** [texts]: the transcribed pieces in order; [lang]: "it", "fr", "qc" or "en". */
    fun extractive(texts: List<String>, lang: String, maxPoints: Int = 5): Result {
        val code = I18n.base(lang).let { if (it in STOPWORDS) it else "it" }
        val stop = STOPWORDS.getValue(code)
        fun tokens(s: String) = wordRx.findAll(s.lowercase()).map { it.value }.filter { it !in stop && it.length > 2 }.toList()
        var sentences = LinkedHashSet(texts.flatMap { splitSentences(it) }).toList()
        val freq = HashMap<String, Int>()
        for (s in sentences) for (w in tokens(s)) freq[w] = (freq[w] ?: 0) + 1
        sentences = sentences.filter { s ->
            val toks = tokens(s)
            toks.size >= 4 && toks.toSet().size.toDouble() / toks.size >= 0.7 && s.length <= 280
        }
        val scored = sentences.mapIndexed { idx, s ->
            val toks = tokens(s)
            Triple(toks.sumOf { freq[it] ?: 0 } / toks.size.toDouble().pow(0.7), idx, s)
        }
        val best = scored.sortedWith(compareByDescending<Triple<Double, Int, String>> { it.first }
            .thenByDescending { it.second }).take(maxPoints)
        val summary = best.sortedBy { it.second }.map { it.third }
        val act = Cleanup.rx(ACTIONS.getValue(code), ignoreCase = true)
        val dec = Cleanup.rx(DECISIONS.getValue(code), ignoreCase = true)
        val actions = sentences.filter { act.containsMatchIn(it) && !it.trimEnd().endsWith("?") }.take(10)
        val decisions = sentences.filter { dec.containsMatchIn(it) && it !in actions }.take(10)
        return Result(summary, decisions, actions)
    }
}
