/*
 * Which names in a file path are language tags.
 *
 * A translation file pattern captures any text where the language goes (`web/{file_tag}.json`), and the Commit
 * screen and the automatic commit act on what it captures, so a shape test is not enough: `app`, `web` and
 * `log` look like three-letter codes. A tag counts only when each of its parts is a code in the lists below.
 * Tags the project itself spells are accepted by the caller whatever their form (finishModel.ts).
 *
 * No vscode import.
 */

/** A set from a space-separated list, kept as text so the lists stay readable. */
const words = (text: string): ReadonlySet<string> => new Set(text.split(" "));

/** ISO 639-1: every two-letter language code, with the three retired ones Android and Java still write (in iw ji). */
const TWO_LETTER = words("aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy da "
  + "de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id ie ig ii ik "
  + "in io is it iu iw ja ji jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml "
  + "mn mr ms mt my na nb nd ne ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si "
  + "sk sl sm sn so sq sr ss st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo "
  + "za zh zu");

/**
 * Three-letter codes used by software translations (ISO 639-2 and 639-3). Chosen, not complete: codes that are
 * also common file or folder names (app, web, map, dev, log, bin, ext, pro, car, man, min) are left out; a project
 * that uses one declares it.
 */
const THREE_LETTER = words("ace ady afh agq ain alt ang anp arn arp ars arw asa ast ava awa ban bas bax bbj bej bem bez bfd bgn bho bik bkm "
  + "bqi bra brh brx bss bua byn byv cch ccp ceb cgg chm chn cho chp chr chy ckb cmn cnr cps crh crs csb dak dar dav "
  + "dgr dje doi dsb dtp dua dum dyo dyu dzg ebu efi egl egy eka elx enm esu ewo fil fon frc frm fro frp frr frs fur "
  + "gaa gag gan gba gbz gez gil glk gmh goh gom gon gor grb grc gsw guc gur guz gwi hai hak haw hif hil hmn hsb hsn "
  + "hup iba ibb ilo inh izh jbo jgo jmc jpr jrb jut kaa kab kac kaj kam kaw kbd kbl kcg kde kea kfo kgp kha kho khq "
  + "khw kiu kkj kln kmb koi kok kos kpe krc kri krj krl kru ksb ksf ksh kum kut lad lah lam lez lfn lij liv lkt lmo "
  + "loz lrc ltg lua lui lun luo lus luy lzh lzz maf mag mai mak mas mde mdf mdr mer mfe mga mgh mgo mic mnc mni moh "
  + "mos mrj mua mus mwl mwr mwv mye myv mzn nan naq nds nia niu njo nmg nnh nog nqo nso nus nwc nym nyn nyo nzi osa "
  + "ota pag pam pap pau pcd pcm pdc pdt peo pfl phn pms pnt pon prg prs qps quc qug raj rgn rhg rif rof rtm rue rug "
  + "rup rwk sah saq sas sat saz sba sbp scn sco sdc sdh seh sei ses sga sgs shi shn shu sli sma smj smn snk sog srn "
  + "srr ssy stq suk sus sux swb swc syc syr szl tcy tem teo ter tet tig tiv tkl tkr tlh tli tly tmh tpi tru trv tsd "
  + "ttt tum tvl twq tyv tzm udm uga umb vai vec vep vls vmf vro vun wae wal war wbp wuu xal xmf xog yao yav ybb yrl "
  + "yue zbl zea zgh zun zza");

/** ISO 15924 scripts that appear in language tags. */
const SCRIPTS = words("adlm arab armn beng bopo brai cans cher cyrl deva ethi geor grek gujr guru hang hani hans hant hebr "
  + "hira java jpan kana khmr knda kore laoo latn mlym mong mtei mymr nkoo olck orya sinh sund syrc taml telu tfng thaa "
  + "thai tibt vaii yiii");

/** ISO 3166-1 regions (with XA, XB and XK) that can follow a language. */
const REGIONS = words("ac ad ae af ag ai al am ao aq ar as at au aw ax az ba bb bd be bf bg bh bi bj bl bm bn bo bq br bs bt "
  + "bv bw by bz ca cc cd cf cg ch ci ck cl cm cn co cr cu cv cw cx cy cz de dg dj dk dm do dz ea ec ee eg eh er es et "
  + "eu fi fj fk fm fo fr ga gb gd ge gf gg gh gi gl gm gn gp gq gr gs gt gu gw gy hk hm hn hr ht hu ic id ie il im in "
  + "io iq ir is it je jm jo jp ke kg kh ki km kn kp kr kw ky kz la lb lc li lk lr ls lt lu lv ly ma mc md me mf mg mh "
  + "mk ml mm mn mo mp mq mr ms mt mu mv mw mx my mz na nc ne nf ng ni nl no np nr nu nz om pa pe pf pg ph pk pl pm pn "
  + "pr ps pt pw py qa re ro rs ru rw sa sb sc sd se sg sh si sj sk sl sm sn so sr ss st sv sx sy sz ta tc td tf tg th "
  + "tj tk tl tm tn to tr tt tv tw tz ua ug um us uy uz va vc ve vg vi vn vu wf ws xa xb xk ye yt za zm zw");

/** Variants and glibc modifiers translation files carry. */
const VARIANTS = words("arevela arevmda ekavsk ekavian fonipa ijekavsk ijekavian latin cyrillic euro iqtelif posix ploc "
  + "ploca plocm pinyin tarask valencia wadegile");

/** One part after the language: a script, a region (also Android's rXX and the UN numbers) or a variant. */
function isSubtag(part: string): boolean {
  if (SCRIPTS.has(part) || REGIONS.has(part) || VARIANTS.has(part)) {
    return true;
  }
  // es-419; Android writes a region as rBR.
  return /^\d{3}$/.test(part) || (part.length === 3 && part.startsWith("r") && REGIONS.has(part.slice(1)));
}

/**
 * True when `tag`, as written in a file name, is a language tag: fr, pt_BR, zh-Hans-TW, es-419, pt-rBR,
 * b+sr+Latn (Android), sr@latin, en-x-pirate (private use).
 */
export function isLanguageTag(tag: string): boolean {
  let text = tag.toLowerCase();
  // glibc's modifier ("ca@valencia") is a variant written another way.
  const at = text.indexOf("@");
  if (at >= 0) {
    if (!VARIANTS.has(text.slice(at + 1))) {
      return false;
    }
    text = text.slice(0, at);
  }
  // Android's long form starts with "b+" and joins with "+"; it holds an ordinary tag.
  const parts = text.startsWith("b+") ? text.slice(2).split("+") : text.split(/[-_]/);
  const language = parts[0];
  if (!TWO_LETTER.has(language) && !THREE_LETTER.has(language)) {
    return false;
  }
  for (let i = 1; i < parts.length; i++) {
    // Everything after "x" is the project's own wording, by the tag standard.
    if (parts[i] === "x") {
      return i < parts.length - 1 && parts.slice(i + 1).every((p) => /^[a-z0-9]{1,8}$/.test(p));
    }
    if (!isSubtag(parts[i])) {
      return false;
    }
  }
  return true;
}
