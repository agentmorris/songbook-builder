/* transposer.js — chord transposition + page chrome for the songbook.
 *
 * Adapted from js/topHeadInsert.txt. Two material changes vs. the legacy:
 *
 *   1. Songs use the new HTML structure: each chord is a <span class="ch">
 *      inside a <span class="chunk">. The legacy used <td> cells inside a
 *      <tr class="ch"> row, which this script no longer assumes.
 *
 *   2. Split-mode / single-page-mode differences are driven by a
 *      `data-mode` attribute on <body> (values "full" or "split") rather
 *      than by renamer-style post-processing of two parallel functions.
 */

var songLinks = window.songLinks || [];

var guitarChallenges = [
    "Play all chords as triads using only the top three strings.",
    "Play all chords as triads using only the D, G, and B strings.",
    "Play all chords as triads using only the bottom three strings.",
    "Voice every chord using Drop 2 voicings on the top four strings.",
    "Voice every chord using Drop 3 voicings on the 6th, 4th, 3rd, and 2nd strings.",
    "Play chords using only the A, D, and G strings.",
    "Limit every chord shape to exactly three notes.",
    "Omit the root note from every chord voicing.",
    "Omit the third from every chord, playing them as sus2 or sus4 chords.",
    "Play all chords without the fifth.",
    "Play only shell voicings consisting of the root, 3rd, and 7th.",
    "Voice chords such that the interval between the lowest and highest note is less than one octave.",
    "Voice chords such that the interval between the lowest and highest note is more than two octaves.",
    "Convert all major triads to major 7th chords.",
    "Convert all major triads to major 9th chords.",
    "Convert all minor triads to minor 9th chords.",
    "Convert all minor triads to minor 11th chords.",
    "Add a 13th to every dominant 7th chord.",
    "Replace every dominant 7th with an Altered Dominant containing a b9 or #9.",
    "Replace every major chord with a 6/9 voicing.",
    "Add a #11 to every major chord to create a Lydian sound.",
    "Play every chord with an added 9th, omitting the root.",
    "Replace every V chord with its tritone substitution.",
    "Precede every chord with a diminished 7th chord a semitone below it.",
    "Insert a backdoor dominant (bVII7) leading into every instance of the tonic chord.",
    "Reharmonize one chord per phrase to be non-diatonic.",
    "Voice chords so the top note moves upwards in diatonic steps for an entire phrase.",
    "Voice chords so the top note descends chromatically throughout the progression.",
    "Voice chords so the bass note moves upwards diatonically.",
    "Voice chords so the bass note moves downwards diatonically.",
    "Use inversions to keep the bass note on the 5th string for the entire song.",
    "Force every chord to be played between the 5th and 9th frets.",
    "Alternate between a closed triad voicing and an extended voicing every other bar.",
    "Use a constant structure approach by moving the exact same chord shape to different roots regardless of the key.",
    "Play all chords as slash chords where the bass note is the 3rd of the chord.",
    "Play all chords as slash chords where the bass note is the 5th of the chord.",
    "Add 9ths to every other chord.",
    "About once per verse, add an interesting passing chord with at least one non-diatonic note.",
    "Voice every chord without using your index finger.",
    "Play triads where the notes are on non-adjacent strings.",
    "Ensure every chord voicing includes more than one octave between the lowest note and the next-highest note.",
    "Voice chords using at least three notes located on adjacent strings within a 3-fret span.",
    "Choose a 4-fret box and voice every chord without leaving that box.",
    "Play every chord using only two notes that represent the essential harmony.",
    "Replace every dominant 7th chord with a 7#9 voicing.",
    "Replace every minor 7th chord with a minor 6th voicing.",
    "Replace every major 7th chord with a major 6th voicing.",
    "Replace every major chord with a sus4 voicing, resolving to the major triad on the last beat.",
    "Play only the 3rd and 7th of every chord.",
    "Keep the highest note of your voicing exactly the same for at least 4 bars.",
    "Keep a note on the G or D string constant between chord changes wherever possible.",
    "If the root note moves up, the top note of your voicing must move down.",
    "Alternate strictly between 1st inversion and 2nd inversion voicings.",
    "Re-voice the progression so the bass notes move in half-steps as often as possible.",
    "Every time the chord changes, jump the voicing to a different octave than the previous one.",
    "Voice every chord using only the 6th, 4th, and 3rd strings.",
    "Play all chords as add 9 chords.",
    "Substitute every minor chord with a minor 7b5.",
    "Play the bass note of the chord on the low E string and the rest of the voicing on the top three strings.",
    "Replace every minor chord with a minor(maj7) chord."
];

function getUrlParameter(name) {
    name = name.replace(/[\[]/, '\\[').replace(/[\]]/, '\\]');
    var regex = new RegExp('[\\?&]' + name + '=([^&#]*)');
    var results = regex.exec(location.search);
    return results === null ? '' : decodeURIComponent(results[1].replace(/\+/g, ' '));
}

function applyUrlTransposition() {
    var keyChange = getUrlParameter('keychange') || getUrlParameter('key');
    if (keyChange && !isNaN(parseInt(keyChange, 10))) {
        var songId = window.location.hash || ("#" + $(".song").first().attr('id'));
        if (songId) {
            transposeSong(songId, parseInt(keyChange, 10));
        }
    }
}

$(window).on('load', function () {
    var mode = $('body').attr('data-mode') || 'full';

    // Discover song anchors for the random-song button.
    if (songLinks.length === 0) {
        $("a").each(function () {
            if (this.href.indexOf("#s_") !== -1) {
                songLinks.push(this.href);
            }
        });
    }

    var keyHandler = (mode === 'split') ? handleKeyPressSplit : handleKeyPress;
    $(window).keydown(keyHandler);
    $(window).scroll(positionScroller);
    $(window).resize(positionScroller);
    $(window).on('hashchange', positionScroller);

    positionScroller();
    applyUrlTransposition();
});

function positionScroller() {
    $('#scroller').css('visibility', 'visible');
    if (window.screen.width > 800) {
        $('#scroller').css({
            position: 'fixed', bottom: 10, right: 10, top: 'auto', left: 'auto'
        });
    } else {
        $('#scroller').css({
            position: 'fixed', top: 5, left: 5, bottom: 'auto', right: 'auto'
        });
    }
}

/* --- chord transposition ----------------------------------------- */

function transposeChord(chord, amount, useSharps) {
    var sharpScale = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
    var flatScale  = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"];
    var targetScale = useSharps ? sharpScale : flatScale;

    // Match every note token (letter + optional accidental). Non-note
    // characters (digits, "m", "/", "sus", etc.) are returned as-is.
    var tokens = chord.match(/[A-G][#b]?|[^A-G]+/g);
    if (tokens === null) return chord;

    for (var i = 0; i < tokens.length; i++) {
        var t = tokens[i];
        if (t.length === 0) continue;
        var idx = sharpScale.indexOf(t);
        if (idx === -1) idx = flatScale.indexOf(t);
        if (idx === -1) continue;  // not a note
        var newIdx = (idx + amount) % 12;
        if (newIdx < 0) newIdx += 12;
        tokens[i] = targetScale[newIdx];
    }
    return tokens.join("");
}

function transposeSong(songSelector, amount) {
    // The data-key on the song element drives the sharp/flat
    // preference of the new spelling: rotating that index lets us
    // pick the right output table.
    var sharpKeyPreferred = [1, 1, 1, 0, 1, 0, 1, 1, 0, 1, 0, 1];
    var sharpMajorKeys = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
    var flatMajorKeys  = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"];
    var sharpMinorKeys = ["Am", "A#m", "Bm", "Cm", "C#m", "Dm", "D#m", "Em", "Fm", "F#m", "Gm", "G#m"];
    var flatMinorKeys  = ["Am", "Bbm", "Bm", "Cm", "Dbm", "Dm", "Ebm", "Em", "Fm", "Gbm", "Gm", "Abm"];

    var $song = $(songSelector);
    var currentKey = $song.attr("data-key") || "C";
    var isMinor = currentKey.indexOf("m") !== -1;
    var majorTable = sharpMajorKeys;  // for display rotation
    var keyIndex = sharpMajorKeys.indexOf(currentKey);
    if (keyIndex === -1) keyIndex = flatMajorKeys.indexOf(currentKey);
    if (keyIndex === -1) { keyIndex = sharpMinorKeys.indexOf(currentKey); isMinor = true; }
    if (keyIndex === -1) { keyIndex = flatMinorKeys.indexOf(currentKey); isMinor = true; }
    if (keyIndex === -1) keyIndex = 0;

    var newKeyIndex = (keyIndex + amount) % 12;
    if (newKeyIndex < 0) newKeyIndex += 12;
    var useSharps = !!sharpKeyPreferred[newKeyIndex];

    $song.find('.ch').each(function () {
        this.textContent = transposeChord(this.textContent, amount, useSharps);
    });

    var newKey = (isMinor ? sharpMinorKeys : sharpMajorKeys)[newKeyIndex];
    if (!useSharps) {
        newKey = (isMinor ? flatMinorKeys : flatMajorKeys)[newKeyIndex];
    }
    $song.attr("data-key", newKey);
}

// onclick handlers for the transpose buttons. The button is wrapped in
// the song's <h2> which is a direct child of <section class="song">,
// so two parentNode hops reach the song element.
function transposeUp(btn)   { transposeSong("#" + btn.parentNode.parentNode.parentNode.id, 1); }
function transposeDown(btn) { transposeSong("#" + btn.parentNode.parentNode.parentNode.id, -1); }

/* --- guitar challenge modal -------------------------------------- */

function showGuitarChallenge() {
    var i = getRandomInt(0, guitarChallenges.length - 1);
    var challenge = guitarChallenges[i];

    var displayDiv = document.getElementById('challengeDisplay');
    if (!displayDiv) {
        displayDiv = document.createElement('div');
        displayDiv.id = 'challengeDisplay';
        displayDiv.className = 'challengeDisplay';
        document.body.appendChild(displayDiv);
    }

    displayDiv.innerHTML =
        '<div class="challengeContent">' +
        '<span class="challengeClose" onclick="hideGuitarChallenge();">&times;</span>' +
        '<h2 style="margin-top:0;">Guitar Challenge</h2>' +
        '<p>' + challenge + '</p>' +
        '</div>';

    displayDiv.style.display = 'block';
    displayDiv.style.opacity = '0';
    setTimeout(function () { displayDiv.style.opacity = '1'; }, 10);
}

function hideGuitarChallenge() {
    var displayDiv = document.getElementById('challengeDisplay');
    if (displayDiv) {
        displayDiv.style.opacity = '0';
        setTimeout(function () { displayDiv.style.display = 'none'; }, 300);
    }
}
