/* Second Take: assemble a multi-shot movie and its content from a line-based spec (headless mode).
   SECONDTAKE_ASSEMBLE=<spec file>. The spec is generated from a validated shot plan (secondtake/assemble.py).
   Paths in bkgd/cutout lines must not contain spaces; content/movie paths may.

   content <path.3cn>                                   start a content file (written on the next "movie")
   bkgd <cno hex> <bmp> <name...>                       544x306 top-down 8-bit BMP in the engine palette
   cutout <cno hex> <width> <height> <bmp pose0> [<bmp pose1> ...] | <name...>
                                                        flat textured actor; palette index 0 is transparent;
                                                        each pose is a custom costume (CMTL chid = pose)
   movie <path.3mm>                                     write content, then start the movie
   scene <bkgd cno hex>                                 new scene (a cut)
   length <frames>                                      scene length (first actor carries the frames)
   actor <tmpl cno hex> <frame> <x> <y> <z>             actor enters at frame
   pos <frame> <x> <y> <z>                              absolute position from this frame (route move event)
   pose <frame> <index>                                 costume change from this frame
   exit <frame>                                         actor leaves the stage
   text <f1> <f2> <x> <y> <w> <h> <size> <r> <g> <b> <font...>|<text, \n for new line>
                                                        editable 3DMM text box visible in [f1, f2)
   end                                                  save the movie */
#include "studio.h"
#include "secondtake.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

ASSERTNAME

const int32_t ksidSecondTakeAsm = 5; // "Expansions/EXPANSIONS" (see secondtake_content.cpp)

static bool _FAddGlA(PCFL pcfl, PGL pgl, CTG ctg, CNO *pcno)
{
    BLCK blck;
    return pcfl->FAdd(pgl->CbOnFile(), ctg, pcno, &blck) && pgl->FWrite(&blck);
}

static bool _FAddGgA(PCFL pcfl, PGG pgg, CTG ctg, CNO *pcno)
{
    BLCK blck;
    return pcfl->FAdd(pgg->CbOnFile(), ctg, pcno, &blck) && pgg->FWrite(&blck);
}

static bool _FPath(const std::string &s, FNI *pfni)
{
    STN stn;
    stn.SetSz(s.c_str());
    return pfni->FBuildFromPath(&stn);
}

// Background from an image: flat far depth, one camera matching the default Second Take camera.
static bool _FBkgdFromBmp(PCFL pcfl, CNO cno, const std::string &bmp, const std::string &name)
{
    FNI fni;
    uint8_t *prgb = pvNil;
    PGL pglclr = pvNil;
    int32_t dxp, dyp;
    bool fUpsideDown;
    if (!_FPath(bmp, &fni) || !FReadBitmap(&fni, &prgb, &pglclr, &dxp, &dyp, &fUpsideDown))
    {
        fprintf(stderr, "secondtake: cannot read %s\n", bmp.c_str());
        return false;
    }
    ReleasePpo(&pglclr);
    if (dxp != kdxpWorkspace || dyp != kdypWorkspace)
    {
        fprintf(stderr, "secondtake: %s is %dx%d, need %dx%d\n", bmp.c_str(), (int)dxp, (int)dyp, kdxpWorkspace,
                kdypWorkspace);
        FreePpv((void **)&prgb);
        return false;
    }
    CNO cnoT, cnoCam;
    BKGDF bkgdf;
    ClearPb(&bkgdf, SIZEOF(bkgdf));
    bkgdf.bo = kboCur;
    bkgdf.osk = koskCur;
    bool fOk = pcfl->FPutPv(&bkgdf, SIZEOF(bkgdf), kctgBkgd, cno);
    STN stn;
    stn.SetSz(name.c_str());
    pcfl->FSetName(kctgBkgd, cno, &stn);
    BDSF bdsf;
    ClearPb(&bdsf, SIZEOF(bdsf));
    bdsf.bo = kboCur;
    bdsf.osk = koskCur;
    bdsf.tagSnd.sid = ksidInvalid;
    fOk =
        fOk && pcfl->FAddPv(&bdsf, SIZEOF(bdsf), kctgBds, &cnoT) && pcfl->FAdoptChild(kctgBkgd, cno, kctgBds, cnoT, 0);
    PGL pglPal = GPT::PglclrGetPalette();
    fOk = fOk && pglPal != pvNil && _FAddGlA(pcfl, pglPal, kctgColorTable, &cnoT) &&
          pcfl->FAdoptChild(kctgBkgd, cno, kctgColorTable, cnoT, 0);
    ReleasePpo(&pglPal);
    PGL pgl = GL::PglNew(SIZEOF(LITE));
    LITE lite;
    ClearPb(&lite, SIZEOF(lite));
    BrMatrix34RotateX(&lite.bmat34, BR_ANGLE_DEG(-25));
    lite.rIntensity = BR_SCALAR(1.0);
    lite.lt = BR_LIGHT_DIRECT;
    pgl->FAdd(&lite);
    fOk = fOk && _FAddGlA(pcfl, pgl, kctgGllt, &cnoT) && pcfl->FAdoptChild(kctgBkgd, cno, kctgGllt, cnoT, 0);
    ReleasePpo(&pgl);
    struct
    {
        CAM cam;
        APOS apos;
    } camf;
    ClearPb(&camf, SIZEOF(camf));
    camf.cam.bo = kboCur;
    camf.cam.osk = koskCur;
    camf.cam.zrHither = BR_SCALAR(1.0);
    camf.cam.zrYon = BR_SCALAR(1000.0);
    camf.cam.aFov = BR_ANGLE_DEG(50);
    camf.cam.apos.xrPlace = BR_SCALAR(0);
    camf.cam.apos.zrPlace = BR_SCALAR(0);
    camf.apos = camf.cam.apos;
    BrMatrix34Identity(&camf.cam.bmat34Cam);
    camf.cam.bmat34Cam.m[3][1] = BR_SCALAR(2.0);
    camf.cam.bmat34Cam.m[3][2] = BR_SCALAR(16.0);
    fOk = fOk && pcfl->FAddPv(&camf, SIZEOF(camf), kctgCam, &cnoCam) &&
          pcfl->FAdoptChild(kctgBkgd, cno, kctgCam, cnoCam, 0);
    RC rc(0, 0, dxp, dyp);
    PMBMP pmbmp = fOk ? MBMP::PmbmpNew(prgb, dxp, dyp, &rc, 0, 0, 0, fmbmpNil, 0) : pvNil;
    FreePpv((void **)&prgb);
    BLCK blck;
    fOk = fOk && pmbmp != pvNil && pcfl->FAdd(pmbmp->CbOnFile(), kctgMbmp, &cnoT, &blck) && pmbmp->FWrite(&blck) &&
          pcfl->FAdoptChild(kctgCam, cnoCam, kctgMbmp, cnoT, 0);
    ReleasePpo(&pmbmp);
    PZBMP pzbmp = ZBMP::PzbmpNew(dxp, dyp); // filled with 0xFFFF: everything is behind the actors
    fOk = fOk && pzbmp != pvNil && pzbmp->FWrite(pcfl, kctgZbmp, &cnoT) &&
          pcfl->FAdoptChild(kctgCam, cnoCam, kctgZbmp, cnoT, 0);
    ReleasePpo(&pzbmp);
    fprintf(stderr, "secondtake: bkgd 0x%x '%s' %s\n", (unsigned)cno, name.c_str(), fOk ? "ok" : "FAILED");
    return fOk;
}

// Quad of w x h world units, bottom centre at the origin, facing the camera (+z), both sides, UV 0..1.
static PMODL _PmodlQuad(double w, double h)
{
    BRV rgbrv[4];
    BRF rgbrf[4];
    ClearPb(rgbrv, SIZEOF(rgbrv));
    ClearPb(rgbrf, SIZEOF(rgbrf));
    for (int i = 0; i < 4; i++)
    {
        rgbrv[i].p.v[0] = BrFloatToScalar((i & 1) ? w / 2 : -w / 2);
        rgbrv[i].p.v[1] = BrFloatToScalar((i & 2) ? h : 0);
        rgbrv[i].map.v[0] = BrFloatToScalar((i & 1) ? 0.999 : 0.0);
        rgbrv[i].map.v[1] = BrFloatToScalar((i & 2) ? 0.0 : 0.999); // image row 0 at the top
    }
    static const uint16_t rgf[4][3] = {{0, 1, 3}, {0, 3, 2}, {0, 3, 1}, {0, 2, 3}};
    for (int i = 0; i < 4; i++)
        for (int j = 0; j < 3; j++)
            rgbrf[i].vertices[j] = rgf[i][j];
    return MODL::PmodlNew(4, rgbrv, 4, rgbrf);
}

static bool _FWriteBmdlA(PCFL pcfl, PMODL pmodl, CNO cno)
{
    PBMDL pbmdl = pmodl->Pbmdl();
    int32_t cver = pbmdl->nprepared_vertices, cfac = pbmdl->nprepared_faces;
    int32_t cb = SIZEOF(MODLF) + cver * SIZEOF(BRV) + cfac * SIZEOF(BRFF);
    uint8_t *pb = pvNil;
    if (!FAllocPv((void **)&pb, cb, fmemClear, mprNormal))
        return false;
    MODLF *pmodlf = (MODLF *)pb;
    pmodlf->bo = kboCur;
    pmodlf->osk = koskCur;
    pmodlf->cver = (int16_t)cver;
    pmodlf->cfac = (int16_t)cfac;
    pmodlf->rRadius = pbmdl->radius;
    pmodlf->brb = pbmdl->bounds;
    pmodlf->bvec3Pivot = pbmdl->pivot;
    CopyPb(pbmdl->prepared_vertices, pb + SIZEOF(MODLF), cver * SIZEOF(BRV));
    BRFF *pbrff = (BRFF *)(pb + SIZEOF(MODLF) + cver * SIZEOF(BRV));
    for (int32_t i = 0; i < cfac; i++)
    {
        BRF *pbrf = &pbmdl->prepared_faces[i];
        for (int j = 0; j < 3; j++)
        {
            pbrff[i].vertices[j] = pbrf->vertices[j];
            pbrff[i].edges[j] = pbrf->edges[j];
        }
        pbrff[i].material = 0;
        pbrff[i].smoothing = pbrf->smoothing;
        pbrff[i].flags = pbrf->flags;
        pbrff[i].n = pbrf->n;
        pbrff[i].d = pbrf->d;
    }
    bool fOk = pcfl->FPutPv(pb, cb, kctgBmdl, cno);
    FreePpv((void **)&pb);
    return fOk;
}

static bool _FCutout(PCFL pcfl, CNO cno, double w, double h, const std::vector<std::string> &poses,
                     const std::string &name)
{
    CNO cnoT, cnoActn;
    TMPLF tmplf;
    ClearPb(&tmplf, SIZEOF(tmplf));
    tmplf.bo = kboCur;
    tmplf.osk = koskCur;
    bool fOk = pcfl->FPutPv(&tmplf, SIZEOF(tmplf), kctgTmpl, cno);
    STN stn;
    stn.SetSz(name.c_str());
    pcfl->FSetName(kctgTmpl, cno, &stn);
    int16_t swNil = ivNil, swZero = 0;
    PGL pgl = GL::PglNew(SIZEOF(int16_t));
    pgl->FAdd(&swNil);
    fOk = fOk && _FAddGlA(pcfl, pgl, kctgGlpi, &cnoT) && pcfl->FAdoptChild(kctgTmpl, cno, kctgGlpi, cnoT, 0);
    ReleasePpo(&pgl);
    pgl = GL::PglNew(SIZEOF(int16_t));
    pgl->FAdd(&swZero);
    fOk = fOk && _FAddGlA(pcfl, pgl, kctgGlbs, &cnoT) && pcfl->FAdoptChild(kctgTmpl, cno, kctgGlbs, cnoT, 0);
    ReleasePpo(&pgl);
    // GGCM: body part set 0 offers every pose as a custom material
    PGG pgg = GG::PggNew(SIZEOF(int32_t));
    std::vector<int32_t> rgcmid;
    for (size_t i = 0; i < poses.size(); i++)
        rgcmid.push_back((int32_t)i);
    int32_t ccmid = (int32_t)rgcmid.size();
    pgg->FAdd(SIZEOF(int32_t) * ccmid, pvNil, rgcmid.data(), &ccmid);
    fOk = fOk && _FAddGgA(pcfl, pgg, kctgGgcm, &cnoT) && pcfl->FAdoptChild(kctgTmpl, cno, kctgGgcm, cnoT, 0);
    ReleasePpo(&pgg);
    for (size_t i = 0; fOk && i < poses.size(); i++)
    {
        CNO cnoCmtl;
        CMTLF cmtlf = {kboCur, koskCur, 0};
        fOk = pcfl->FAddPv(&cmtlf, SIZEOF(cmtlf), kctgCmtl, &cnoCmtl) &&
              pcfl->FAdoptChild(kctgTmpl, cno, kctgCmtl, cnoCmtl, (CHID)i);
        char szName[32];
        snprintf(szName, sizeof(szName), "Pose %d", (int)i);
        stn.SetSz(szName);
        pcfl->FSetName(kctgCmtl, cnoCmtl, &stn);
        FNI fni;
        PMTRL pmtrl = (fOk && _FPath(poses[i], &fni)) ? MTRL::PmtrlNewFromBmp(&fni, pvNil) : pvNil;
        if (pmtrl == pvNil)
            fprintf(stderr, "secondtake: cannot read texture %s\n", poses[i].c_str());
        fOk = fOk && pmtrl != pvNil && pmtrl->FWrite(pcfl, kctgMtrl, &cnoT) &&
              pcfl->FAdoptChild(kctgCmtl, cnoCmtl, kctgMtrl, cnoT, 0);
        ReleasePpo(&pmtrl);
    }
    PMODL pmodl = _PmodlQuad(w, h);
    fOk = fOk && pmodl != pvNil && _FWriteBmdlA(pcfl, pmodl, cno) && pcfl->FAdoptChild(kctgTmpl, cno, kctgBmdl, cno, 0);
    ReleasePpo(&pmodl);
    ACTNF actnf = {kboCur, koskCur, 0}; // no rotation along the path: the card keeps facing the camera
    fOk = fOk && pcfl->FAddPv(&actnf, SIZEOF(actnf), kctgActn, &cnoActn) &&
          pcfl->FAdoptChild(kctgTmpl, cno, kctgActn, cnoActn, 0);
    stn.SetSz(PszLit("Stand"));
    pcfl->FSetName(kctgActn, cnoActn, &stn);
    pgg = GG::PggNew(SIZEOF(CEL));
    CEL cel = {(CHID)ivNil, BR_SCALAR(0.5)};
    CPS cps = {0, 0};
    pgg->FAdd(SIZEOF(CPS), pvNil, &cps, &cel);
    fOk = fOk && _FAddGgA(pcfl, pgg, kctgGgcl, &cnoT) && pcfl->FAdoptChild(kctgActn, cnoActn, kctgGgcl, cnoT, 0);
    ReleasePpo(&pgg);
    pgl = GL::PglNew(SIZEOF(BMAT34));
    BMAT34 bmat;
    BrMatrix34Identity(&bmat);
    pgl->FAdd(&bmat);
    fOk = fOk && _FAddGlA(pcfl, pgl, kctgGlxf, &cnoT) && pcfl->FAdoptChild(kctgActn, cnoActn, kctgGlxf, cnoT, 0);
    ReleasePpo(&pgl);
    fprintf(stderr, "secondtake: cutout 0x%x '%s' %d poses %s\n", (unsigned)cno, name.c_str(), (int)poses.size(),
            fOk ? "ok" : "FAILED");
    return fOk;
}

static std::vector<std::string> _Split(const std::string &s)
{
    std::vector<std::string> v;
    size_t i = 0;
    while (i < s.size())
    {
        while (i < s.size() && (s[i] == ' ' || s[i] == '\t'))
            i++;
        size_t j = i;
        while (j < s.size() && s[j] != ' ' && s[j] != '\t')
            j++;
        if (j > i)
            v.push_back(s.substr(i, j - i));
        i = j;
    }
    return v;
}

static TAG _Tag(CTG ctg, CNO cno)
{
    TAG tag;
    ClearPb(&tag, SIZEOF(tag));
    tag.sid = ksidSecondTakeAsm;
    tag.ctg = ctg;
    tag.cno = cno;
    return tag;
}

struct ASM
{
    PMCC pmcc = pvNil;
    PCFL pcfl = pvNil; // content being written
    FNI fniContent;
    PMVIE pmvie = pvNil;
    std::string movie;
    PACTR pactr = pvNil; // last actor
    bool fLengthDone = false;
    int32_t cfrm = 0;
};

static bool _FGotoA(ASM &a, int32_t nfrm)
{
    PSCEN pscen = a.pmvie->Pscen();
    if (nfrm < pscen->NfrmFirst() || nfrm > pscen->NfrmLast())
    {
        fprintf(stderr, "secondtake: frame %d outside the scene [%d,%d]\n", (int)nfrm, (int)pscen->NfrmFirst(),
                (int)pscen->NfrmLast());
        return false;
    }
    return pscen->FGotoFrm(nfrm);
}

static bool _FLine(ASM &a, const std::string &line, int lineno)
{
    std::string head = line, tail;
    size_t bar = line.find('|');
    if (bar != std::string::npos)
    {
        head = line.substr(0, bar);
        tail = line.substr(bar + 1);
    }
    std::vector<std::string> v = _Split(head);
    if (v.empty() || v[0][0] == '#')
        return true;
    const std::string &op = v[0];
    // "content" and "movie" take the rest of the line as a path (it may contain spaces)
    std::string rest;
    if (op == "content" || op == "movie")
    {
        size_t at = head.find(op) + op.size();
        while (at < head.size() && (head[at] == ' ' || head[at] == '\t'))
            at++;
        rest = head.substr(at);
        v.resize(2);
        v[1] = rest;
    }
    auto num = [&](size_t i) { return i < v.size() ? atof(v[i].c_str()) : 0.0; };
    auto hex = [&](size_t i) { return (CNO)strtoul(i < v.size() ? v[i].c_str() : "0", nullptr, 16); };
    if (op == "content" && v.size() == 2)
    {
        if (!_FPath(v[1], &a.fniContent) || (a.pcfl = CFL::PcflCreate(&a.fniContent, fcflNil)) == pvNil)
            return false;
        return true;
    }
    if (op == "bkgd" && v.size() >= 4 && a.pcfl != pvNil)
    {
        std::string name = v[3];
        for (size_t i = 4; i < v.size(); i++)
            name += " " + v[i];
        return _FBkgdFromBmp(a.pcfl, hex(1), v[2], name);
    }
    if (op == "cutout" && v.size() >= 5 && a.pcfl != pvNil)
    {
        std::vector<std::string> poses(v.begin() + 4, v.end());
        size_t t0 = tail.find_first_not_of(" \t");
        std::string name = (t0 == std::string::npos) ? "Cut-out" : tail.substr(t0);
        return _FCutout(a.pcfl, hex(1), num(2), num(3), poses, name);
    }
    if (op == "movie" && v.size() == 2)
    {
        if (a.pcfl != pvNil)
        {
            bool fOk = a.pcfl->FSave(KLCONST4('C', 'H', 'M', 'P'));
            ReleasePpo(&a.pcfl);
            if (!fOk)
                return false;
            fprintf(stderr, "secondtake: content saved\n");
        }
        a.movie = v[1];
        a.pmvie = MVIE::PmvieNew(vpapp->FSlowCPU(), a.pmcc);
        return a.pmvie != pvNil;
    }
    if (a.pmvie == pvNil)
        return false;
    if (op == "scene" && v.size() == 2)
    {
        TAG tag = _Tag(kctgBkgd, hex(1));
        a.pactr = pvNil;
        a.fLengthDone = false;
        bool fOk = a.pmvie->FAddScen(&tag);
        fprintf(stderr, "secondtake: scene %d bkgd 0x%x %s\n", (int)a.pmvie->Iscen(), (unsigned)tag.cno,
                fOk ? "ok" : "FAILED");
        return fOk;
    }
    if (op == "length" && v.size() == 2)
    {
        a.cfrm = (int32_t)num(1);
        return true;
    }
    if (op == "actor" && v.size() == 6)
    {
        TAG tag = _Tag(kctgTmpl, hex(1));
        int32_t nfrm = (int32_t)num(2);
        if (a.fLengthDone && !_FGotoA(a, nfrm))
            return false;
        if (!a.pmvie->FInsActr(&tag))
            return false;
        a.pactr = a.pmvie->Pscen()->PactrSelected();
        BRS xr, yr, zr;
        bool fMoved;
        a.pactr->GetXyzWorldInspect(&xr, &yr, &zr);
        if (!a.pactr->FMoveRoute(BrsSub(BrFloatToScalar(num(3)), xr), BrsSub(BrFloatToScalar(num(4)), yr),
                                 BrsSub(BrFloatToScalar(num(5)), zr), &fMoved, fmafEntireSubrte))
            return false;
        if (!a.fLengthDone)
        {
            // the first actor of a scene records the scene length: stationary frames
            PACTR pactrRestore = pvNil;
            uint32_t ts = 1000;
            bool fOk = a.pactr->FDup(&pactrRestore) && a.pactr->FBeginRecord(ts, fTrue, pactrRestore);
            for (int32_t i = 1; fOk && i < a.cfrm; i++)
            {
                bool fLonger, fStep;
                ts += kdtsThreshRte + 1;
                fOk = a.pactr->FRecordMove(rZero, rZero, rZero, fmafNil, ts, &fLonger, &fStep, pactrRestore);
            }
            fOk = fOk && a.pactr->FEndRecord(fTrue, pactrRestore);
            ReleasePpo(&pactrRestore);
            a.fLengthDone = true;
            fprintf(stderr, "secondtake: scene frames %d..%d\n", (int)a.pmvie->Pscen()->NfrmFirst(),
                    (int)a.pmvie->Pscen()->NfrmLast());
            return fOk;
        }
        return true;
    }
    if (op == "pos" && v.size() == 5 && a.pactr != pvNil)
    {
        if (!_FGotoA(a, (int32_t)num(1)))
            return false;
        BRS xr, yr, zr;
        bool fMoved;
        a.pactr->GetXyzWorldInspect(&xr, &yr, &zr);
        return a.pactr->FMoveRoute(BrsSub(BrFloatToScalar(num(2)), xr), BrsSub(BrFloatToScalar(num(3)), yr),
                                   BrsSub(BrFloatToScalar(num(4)), zr), &fMoved, fmafNil);
    }
    if (op == "pose" && v.size() == 3 && a.pactr != pvNil)
    {
        if (!_FGotoA(a, (int32_t)num(1)))
            return false;
        TAG tagNone; // FSetCostumeCore copies *ptag even for custom materials (actor.cpp)
        ClearPb(&tagNone, SIZEOF(tagNone));
        return a.pactr->FSetCostumeCore(0, &tagNone, (int32_t)num(2), tYes);
    }
    if (op == "exit" && v.size() == 2 && a.pactr != pvNil)
        return _FGotoA(a, (int32_t)num(1)) && a.pactr->FRemFromStageCore();
    if (op == "text" && v.size() >= 12)
    {
        PSCEN pscen = a.pmvie->Pscen();
        int32_t f1 = (int32_t)num(1), f2 = (int32_t)num(2);
        RC rc((int32_t)num(3), (int32_t)num(4), (int32_t)(num(3) + num(5)), (int32_t)(num(4) + num(6)));
        std::string font = v[11];
        for (size_t i = 12; i < v.size(); i++)
            font += " " + v[i];
        std::string text;
        for (size_t i = 0; i < tail.size(); i++)
        {
            if (tail[i] == '\\' && i + 1 < tail.size() && tail[i + 1] == 'n')
            {
                text += '\r'; // 3DMM paragraph break
                i++;
            }
            else
                text += tail[i];
        }
        if (!_FGotoA(a, f1))
            return false;
        PTBOX ptbox = TBOX::PtboxNew(pscen, &rc, fTrue);
        if (ptbox == pvNil)
            return false;
        CHP chp;
        chp.Clear();
        STN stnFont;
        stnFont.SetSz(font.c_str());
        int32_t onn;
        chp.onn = vntl.FGetOnn(&stnFont, &onn) ? onn : vntl.OnnSystem();
        chp.dypFont = (int32_t)num(7);
        chp.acrFore = ACR((uint8_t)num(8), (uint8_t)num(9), (uint8_t)num(10));
        chp.acrBack = ACR(fTrue, fTrue);
        // No undo while inserting: TBOX::FAddUndo looks the box up in the scene, and SCEN::PtboxFromItbox never
        // returns for a box that is not in the scene yet (infinite loop).
        ptbox->SetCundbMax(0);
        bool fOk = ptbox->FReplaceRgch((void *)text.c_str(), (int32_t)text.size(), 0, 0, &chp, pvNil, fdocNil);
        ptbox->SetStartFrame(f1);
        fOk = fOk && pscen->FAddTboxCore(ptbox) && ptbox->FGotoFrame(f1);
        ptbox->SetCundbMax(1);
        if (fOk && f2 <= pscen->NfrmLast())
        {
            fOk = _FGotoA(a, f2) && ptbox->FGotoFrame(f2);
            if (fOk)
                ptbox->HideCore();
        }
        ReleasePpo(&ptbox);
        fprintf(stderr, "secondtake: text [%d,%d) %s\n", (int)f1, (int)f2, fOk ? "ok" : "FAILED");
        return fOk;
    }
    if (op == "end" && v.size() == 1)
    {
        FNI fni;
        bool fOk = _FPath(a.movie, &fni) && a.pmvie->FSaveToFni(&fni, fFalse);
        fprintf(stderr, "secondtake: movie saved %s (%d scenes)\n", fOk ? "ok" : "FAILED", (int)a.pmvie->Cscen());
        return fOk;
    }
    fprintf(stderr, "secondtake: spec line %d not understood: %s\n", lineno, line.c_str());
    return false;
}

bool SecondTakeAssemble(PMCC pmcc, const char *pszSpec)
{
    FILE *pf = fopen(pszSpec, "r");
    if (pf == nullptr)
        return false;
    ASM a;
    a.pmcc = pmcc;
    char sz[4096];
    bool fOk = true;
    int lineno = 0;
    while (fOk && fgets(sz, sizeof(sz), pf))
    {
        lineno++;
        std::string line(sz);
        while (!line.empty() && (line.back() == '\n' || line.back() == '\r'))
            line.pop_back();
        if (getenv("SECONDTAKE_ASM_TRACE") != pvNil)
            fprintf(stderr, "secondtake: asm %d: %s\n", lineno, line.substr(0, 60).c_str());
        fOk = _FLine(a, line, lineno);
        if (!fOk)
            fprintf(stderr, "secondtake: assemble failed at line %d: %s\n", lineno, line.c_str());
    }
    fclose(pf);
    ReleasePpo(&a.pcfl);
    ReleasePpo(&a.pmvie);
    return fOk;
}

// Draw the visible text boxes of the current frame into the BWLD buffer (headless preview / export).
void SecondTakeDrawText(PMVIE pmvie)
{
    PSCEN pscen = pmvie->Pscen();
    PGPT pgpt = pmvie->Pbwld()->PgptWorkingInspect();
    if (pscen == pvNil || pgpt == pvNil)
        return;
    GNV gnv(pgpt);
    bool fTrace = getenv("SECONDTAKE_ASM_TRACE") != pvNil;
    RC rcBuf;
    uint8_t *prgbBefore = pvNil;
    int32_t cbBuf = 0;
    if (fTrace)
    {
        uint8_t *prgb = pgpt->PrgbLockPixels(&rcBuf);
        cbBuf = rcBuf.Dxp() * rcBuf.Dyp();
        if (FAllocPv((void **)&prgbBefore, cbBuf, fmemNil, mprNormal))
            CopyPb(prgb, prgbBefore, cbBuf);
        pgpt->Unlock();
    }
    int32_t cVisible = 0;
    for (int32_t itbox = 0; itbox < pscen->Ctbox(); itbox++)
    {
        PTBOX ptbox = pscen->PtboxFromItbox(itbox);
        if (ptbox == pvNil || !ptbox->FIsVisible())
            continue;
        cVisible++;
        RC rc;
        ptbox->GetRcInspect(&rc);
        CHP chp;
        ptbox->FetchChp(0, &chp);
        gnv.SetFont(chp.onn, chp.grfont, chp.dypFont, tahLeft, tavTop);
        int32_t ccp = ptbox->CpMac() - 1; // TXRD keeps a trailing end-of-text character
        std::string text(ccp > 0 ? ccp : 0, ' ');
        if (ccp > 0)
            ptbox->FetchRgch(0, ccp, (achar *)&text[0]);
        // greedy word wrap inside the box, '\r' starts a new paragraph
        int32_t yp = rc.ypTop + kdzpBorderTbox, dyp = chp.dypFont + chp.dypFont / 4;
        size_t i = 0;
        while (i < text.size() && yp + dyp <= rc.ypBottom + dyp)
        {
            size_t eol = text.find('\r', i);
            if (eol == std::string::npos)
                eol = text.size();
            std::string para = text.substr(i, eol - i);
            while (true)
            {
                size_t fit = para.size();
                RC rcT;
                gnv.GetRcFromRgch(&rcT, para.c_str(), (int32_t)fit, 0, 0);
                while (fit > 0 && rcT.Dxp() > rc.Dxp() - 2 * kdzpBorderTbox)
                {
                    size_t sp = para.rfind(' ', fit - 1);
                    fit = (sp == std::string::npos || sp == 0) ? fit - 1 : sp;
                    gnv.GetRcFromRgch(&rcT, para.c_str(), (int32_t)fit, 0, 0);
                }
                gnv.DrawRgch(para.c_str(), (int32_t)fit, rc.xpLeft + kdzpBorderTbox, yp, chp.acrFore, kacrClear);
                yp += dyp;
                if (fit >= para.size())
                    break;
                para = para.substr(fit + (para[fit] == ' ' ? 1 : 0));
            }
            i = eol + 1;
        }
    }
    if (fTrace && prgbBefore != pvNil)
    {
        uint8_t *prgb = pgpt->PrgbLockPixels(&rcBuf);
        int32_t cChanged = 0;
        for (int32_t i = 0; i < cbBuf; i++)
            cChanged += prgb[i] != prgbBefore[i];
        pgpt->Unlock();
        FreePpv((void **)&prgbBefore);
        fprintf(stderr, "secondtake: overlay frame %d: %d of %d boxes visible, %d px changed\n", (int)pscen->Nfrm(),
                (int)cVisible, (int)pscen->Ctbox(), (int)cChanged);
    }
}
