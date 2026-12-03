/* Second Take: build our own 3DMM content (background + prop template) with the engine's
   own writers, and create a new movie from it. Headless, autoplay (-A) mode only.
   All geometry and pixels here are generated procedurally; no third-party assets are used.

   SECONDTAKE_BUILD=<file.3cn>       write background + template content file, then quit
   SECONDTAKE_NEW=<spec>             create a movie (see _FNewMovie) and save it to SECONDTAKE_OUT
   SECONDTAKE_DUMP_BKGD=<file>       dump CAM + raw ZBMP of the current camera of scene 0
   SECONDTAKE_BKGD_BMP=<file.bmp>    with SECONDTAKE_BUILD: paint the wall pixels (not the column) from this 8-bit
                                     uncompressed 544x306 BMP whose pixels are indices of the engine palette
                                     (secondtake/art.py writes it). The column, its z-buffer and the camera are unchanged.
                                     A bad file fails the build; the caller then falls back to the flat wall.
   SECONDTAKE_ACTOR_BMP=<file.bmp>   with SECONDTAKE_BUILD: the cube template gets a texture instead of the solid colour:
                                     an 8-bit uncompressed BMP (side a power of two, palette = engine palette; secondtake/art.py
                                     writes it) mapped on every face of the same cube (24 vertices with UVs, same size and
                                     position, so motion and occlusion are unchanged). A bad file fails the build.
   SECONDTAKE_ACTOR_SHAPE=billboard  with SECONDTAKE_ACTOR_BMP: instead of the cube, a flat sprite facing the camera (4 x 4
                                     world units, bottom centre on the route point). Palette index 0 of the BMP is transparent,
                                     so a cut-out character shows as its own silhouette. The z-buffer still hides it behind
                                     the column. Default (unset or "cube"): the textured cube above. */
#include "studio.h"
#include "secondtake.h"
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>

ASSERTNAME

// Content source id 5 = "Expansions/EXPANSIONS", a loader slot every stock 3DMMEx build registers
// (utest.cpp vrgExpansionTitles). Install: "Microsoft Kids/EXPANSIONS/secondtake.3cn". The cnos below
// (0x5354....) are chosen not to collide with the 3DMM Expansion Pack if both are installed.
const int32_t ksidSecondTake = 5;
const int32_t kcnoStBkgd = 0x53540001;
const int32_t kcnoStTmpl = 0x53540101;

// Scene geometry (world units; floor is y = 0, camera looks down -z).
struct STSCENE
{
    double xCam = 0.0, yCam = 2.0, zCam = 16.0;
    double fovDeg = 50.0, hither = 1.0, yon = 1000.0;
    // column: axis-aligned box
    double x0 = -0.7, x1 = 0.7, y0 = 0.0, y1 = 7.0, z0 = -0.7, z1 = 0.7;
    int32_t dxp = 544, dyp = 306;
};

// BRender perspective depth -> 16-bit z-buffer value (see 3DMM-BRender FW/matrix4.c,
// FW/fw.h PERSP_DIV_Z; smaller = nearer, 0xFFFF = cleared/far). Offset convention is checked
// against a real background by SECONDTAKE_DUMP_BKGD.
static uint16_t _ZFromDepth(const STSCENE &s, double d, int32_t lwMode)
{
    double y = s.yon, h = s.hither;
    double v = (y + h) / (y - h) - 2.0 * y * h / ((y - h) * d); // -1 at hither, +1 at yon
    // Calibrated on the control scene (run 46459101483): stored = v * 32767, no offset.
    double z = (lwMode == 1) ? v * 32767.0 : 32768.0 + v * 32767.0;
    if (z < 0)
        z = 0;
    if (z > 65534)
        z = 65534;
    return (uint16_t)z;
}

// Ray from camera through pixel centre; returns view depth of the column hit or -1.
static double _DepthColumn(const STSCENE &s, int32_t xp, int32_t yp)
{
    double aspect = (double)s.dxp / s.dyp;
    double scale = 1.0 / tan(s.fovDeg * M_PI / 360.0);
    double xn = (xp + 0.5 - s.dxp / 2.0) / (s.dxp / 2.0);
    double yn = (s.dyp / 2.0 - (yp + 0.5)) / (s.dyp / 2.0);
    // direction in world (camera unrotated): (dx, dy, -1)
    double dx = xn * aspect / scale, dy = yn / scale, dz = -1.0;
    double tmin = 0, tmax = 1e9;
    double o[3] = {s.xCam, s.yCam, s.zCam}, d[3] = {dx, dy, dz};
    double lo[3] = {s.x0, s.y0, s.z0}, hi[3] = {s.x1, s.y1, s.z1};
    for (int i = 0; i < 3; i++)
    {
        double t1 = (lo[i] - o[i]) / d[i], t2 = (hi[i] - o[i]) / d[i];
        if (t1 > t2)
        {
            double t = t1;
            t1 = t2;
            t2 = t;
        }
        if (t1 > tmin)
            tmin = t1;
        if (t2 < tmax)
            tmax = t2;
        if (tmin > tmax)
            return -1;
    }
    return tmin; // with dz = -1, ray parameter t equals view depth
}

static int32_t _IclrNearest(int32_t r, int32_t g, int32_t b)
{
    PGL pglclr = GPT::PglclrGetPalette();
    int32_t iBest = 0, dBest = 1 << 30;
    for (int32_t i = 0; pglclr != pvNil && i < pglclr->IvMac(); i++)
    {
        CLR clr;
        pglclr->Get(i, &clr);
        int32_t dd = (clr.bRed - r) * (clr.bRed - r) + (clr.bGreen - g) * (clr.bGreen - g) +
                     (clr.bBlue - b) * (clr.bBlue - b);
        if (dd < dBest)
        {
            dBest = dd;
            iBest = i;
        }
    }
    ReleasePpo(&pglclr);
    return iBest;
}

// Reads an 8-bit uncompressed BMP of exactly dxp x dyp into prgbOut (top row first). Index 0 is transparent in masked
// bitmaps, so it is replaced by bFallback.
static bool _FLoadWallBmp(const char *psz, int32_t dxp, int32_t dyp, uint8_t bFallback, uint8_t *prgbOut)
{
    FILE *pf = fopen(psz, "rb");
    if (pf == nullptr)
        return false;
    fseek(pf, 0, SEEK_END);
    long cb = ftell(pf);
    fseek(pf, 0, SEEK_SET);
    uint8_t *pb = (cb > 54 && cb < (64 << 20)) ? (uint8_t *)malloc((size_t)cb) : nullptr;
    bool fOk = pb != nullptr && fread(pb, 1, (size_t)cb, pf) == (size_t)cb;
    fclose(pf);
    if (fOk)
    {
        auto u32 = [&](int o) { return (uint32_t)pb[o] | ((uint32_t)pb[o + 1] << 8) | ((uint32_t)pb[o + 2] << 16) | ((uint32_t)pb[o + 3] << 24); };
        int32_t w = (int32_t)u32(18), h = (int32_t)u32(22);
        int32_t ah = h < 0 ? -h : h;
        uint32_t off = u32(10);
        int32_t cbRow = (w + 3) & ~3;
        fOk = pb[0] == 'B' && pb[1] == 'M' && (pb[28] | (pb[29] << 8)) == 8 && u32(30) == 0 && w == dxp && ah == dyp &&
              (int64_t)off + (int64_t)cbRow * ah <= cb;
        for (int32_t y = 0; fOk && y < dyp; y++)
        {
            const uint8_t *pbRow = pb + off + (int64_t)cbRow * (h < 0 ? y : dyp - 1 - y);
            for (int32_t x = 0; x < dxp; x++)
                prgbOut[y * dxp + x] = pbRow[x] == 0 ? bFallback : pbRow[x];
        }
    }
    free(pb);
    return fOk;
}
static bool _FAddGl(PCFL pcfl, PGL pgl, CTG ctg, CNO *pcno)
{
    BLCK blck;
    return pcfl->FAdd(pgl->CbOnFile(), ctg, pcno, &blck) && pgl->FWrite(&blck);
}

static bool _FAddGg(PCFL pcfl, PGG pgg, CTG ctg, CNO *pcno)
{
    BLCK blck;
    return pcfl->FAdd(pgg->CbOnFile(), ctg, pcno, &blck) && pgg->FWrite(&blck);
}

static void _SetIdentity(BMAT34 *pbmat)
{
    BrMatrix34Identity(pbmat);
}

static bool _FBuildBkgd(PCFL pcfl, int32_t cnoBkgd, int32_t lwZMode, const char *pszName)
{
    STSCENE s;
    CNO cno, cnoCam;
    STN stn;
    // BKGD
    BKGDF bkgdf;
    ClearPb(&bkgdf, SIZEOF(bkgdf));
    bkgdf.bo = kboCur;
    bkgdf.osk = koskCur;
    if (!pcfl->FPutPv(&bkgdf, SIZEOF(bkgdf), kctgBkgd, cnoBkgd))
        return false;
    stn.SetSz(pszName);
    pcfl->FSetName(kctgBkgd, cnoBkgd, &stn);
    // BDS (chid 0): no default sound
    BDSF bdsf;
    ClearPb(&bdsf, SIZEOF(bdsf));
    bdsf.bo = kboCur;
    bdsf.osk = koskCur;
    bdsf.tagSnd.sid = ksidInvalid;
    if (!pcfl->FAddPv(&bdsf, SIZEOF(bdsf), kctgBds, &cno) || !pcfl->FAdoptChild(kctgBkgd, cnoBkgd, kctgBds, cno, 0))
        return false;
    // GLCR (chid 0): the current palette, unchanged (bIndexBase 0)
    PGL pglclr = GPT::PglclrGetPalette();
    if (pglclr == pvNil || !_FAddGl(pcfl, pglclr, kctgColorTable, &cno) ||
        !pcfl->FAdoptChild(kctgBkgd, cnoBkgd, kctgColorTable, cno, 0))
        return false;
    ReleasePpo(&pglclr);
    // GLLT: one directional light from upper front-left, one weaker from the right
    PGL pgl = GL::PglNew(SIZEOF(LITE));
    if (pgl == pvNil)
        return false;
    LITE lite;
    ClearPb(&lite, SIZEOF(lite));
    BrMatrix34RotateX(&lite.bmat34, BR_ANGLE_DEG(-35));
    BrMatrix34PostRotateY(&lite.bmat34, BR_ANGLE_DEG(-30));
    lite.rIntensity = BR_SCALAR(1.0);
    lite.lt = BR_LIGHT_DIRECT;
    pgl->FAdd(&lite);
    BrMatrix34RotateY(&lite.bmat34, BR_ANGLE_DEG(60));
    lite.rIntensity = BR_SCALAR(0.5);
    pgl->FAdd(&lite);
    if (!_FAddGl(pcfl, pgl, kctgGllt, &cno) || !pcfl->FAdoptChild(kctgBkgd, cnoBkgd, kctgGllt, cno, 0))
        return false;
    ReleasePpo(&pgl);
    // CAM (chid 0) + one actor placement point
    struct
    {
        CAM cam;
        APOS apos;
    } camf;
    ClearPb(&camf, SIZEOF(camf));
    camf.cam.bo = kboCur;
    camf.cam.osk = koskCur;
    camf.cam.zrHither = BrFloatToScalar(s.hither);
    camf.cam.zrYon = BrFloatToScalar(s.yon);
    camf.cam.aFov = BR_ANGLE_DEG(s.fovDeg);
    camf.cam.apos.xrPlace = BR_SCALAR(5.0);
    camf.cam.apos.yrPlace = BR_SCALAR(0.0);
    camf.cam.apos.zrPlace = BR_SCALAR(2.0);
    camf.apos = camf.cam.apos;
    _SetIdentity(&camf.cam.bmat34Cam);
    camf.cam.bmat34Cam.m[3][0] = BrFloatToScalar(s.xCam);
    camf.cam.bmat34Cam.m[3][1] = BrFloatToScalar(s.yCam);
    camf.cam.bmat34Cam.m[3][2] = BrFloatToScalar(s.zCam);
    if (!pcfl->FAddPv(&camf, SIZEOF(camf), kctgCam, &cnoCam) ||
        !pcfl->FAdoptChild(kctgBkgd, cnoBkgd, kctgCam, cnoCam, 0))
        return false;
    // MBMP: one flat colour, column in a second flat colour
    uint8_t bWall = (uint8_t)_IclrNearest(150, 180, 210);
    uint8_t bColumn = (uint8_t)_IclrNearest(110, 70, 40);
    int32_t cbRow = s.dxp;
    uint8_t *prgb = pvNil;
    if (!FAllocPv((void **)&prgb, cbRow * s.dyp, fmemClear, mprNormal))
        return false;
    PZBMP pzbmp = ZBMP::PzbmpNew(s.dxp, s.dyp);
    if (pzbmp == pvNil)
        return false;
    int32_t cColumn = 0;
    uint8_t *prgbWall = pvNil;
    const char *pszWallBmp = getenv("SECONDTAKE_BKGD_BMP");
    if (pszWallBmp != nullptr)
    {
        if (!FAllocPv((void **)&prgbWall, s.dxp * s.dyp, fmemClear, mprNormal) ||
            !_FLoadWallBmp(pszWallBmp, s.dxp, s.dyp, bWall, prgbWall))
        {
            fprintf(stderr, "secondtake: SECONDTAKE_BKGD_BMP unusable (need 8-bit uncompressed %dx%d BMP)\n", (int)s.dxp,
                    (int)s.dyp);
            return false;
        }
    }
    for (int32_t yp = 0; yp < s.dyp; yp++)
        for (int32_t xp = 0; xp < s.dxp; xp++)
        {
            double d = _DepthColumn(s, xp, yp);
            uint16_t *pz = (uint16_t *)pzbmp->Prgb() + yp * s.dxp + xp;
            if (d > 0)
            {
                prgb[yp * cbRow + xp] = bColumn;
                *pz = _ZFromDepth(s, d, lwZMode);
                cColumn++;
            }
            else
            {
                prgb[yp * cbRow + xp] = prgbWall != pvNil ? prgbWall[yp * s.dxp + xp] : bWall;
                *pz = 0xFFFF;
            }
        }
    if (prgbWall != pvNil)
    {
        FreePpv((void **)&prgbWall);
        fprintf(stderr, "secondtake: wall picture applied from %s\n", pszWallBmp);
    }
    RC rc(0, 0, s.dxp, s.dyp);
    PMBMP pmbmp = MBMP::PmbmpNew(prgb, cbRow, s.dyp, &rc, 0, 0, 0, fmbmpNil, 0);
    FreePpv((void **)&prgb);
    if (pmbmp == pvNil)
        return false;
    BLCK blck;
    if (!pcfl->FAdd(pmbmp->CbOnFile(), kctgMbmp, &cno, &blck) || !pmbmp->FWrite(&blck) ||
        !pcfl->FAdoptChild(kctgCam, cnoCam, kctgMbmp, cno, 0))
        return false;
    ReleasePpo(&pmbmp);
    if (!pzbmp->FWrite(pcfl, kctgZbmp, &cno) || !pcfl->FAdoptChild(kctgCam, cnoCam, kctgZbmp, cno, 0))
        return false;
    ReleasePpo(&pzbmp);
    fprintf(stderr, "secondtake: bkgd 0x%x '%s' zmode %d wall=%d column=%d columnpx=%d\n", (unsigned)cnoBkgd,
            pszName, (int)lwZMode, bWall, bColumn, (int)cColumn);
    return true;
}

// Cube of side 2*r, centred on x/z, sitting on the floor.
static PMODL _PmodlCube(double r)
{
    BRV rgbrv[8];
    BRF rgbrf[12];
    ClearPb(rgbrv, SIZEOF(rgbrv));
    ClearPb(rgbrf, SIZEOF(rgbrf));
    for (int i = 0; i < 8; i++)
    {
        rgbrv[i].p.v[0] = BrFloatToScalar((i & 1) ? r : -r);
        rgbrv[i].p.v[1] = BrFloatToScalar((i & 2) ? 2 * r : 0);
        rgbrv[i].p.v[2] = BrFloatToScalar((i & 4) ? r : -r);
    }
    static const uint16_t rgf[12][3] = {{0, 2, 1}, {1, 2, 3}, {4, 5, 6}, {5, 7, 6}, {0, 1, 4}, {1, 5, 4},
                                        {2, 6, 3}, {3, 6, 7}, {0, 4, 2}, {2, 4, 6}, {1, 3, 5}, {3, 7, 5}};
    for (int i = 0; i < 12; i++)
    {
        for (int j = 0; j < 3; j++)
            rgbrf[i].vertices[j] = rgf[i][j];
        rgbrf[i].smoothing = 0; // flat faces
    }
    return MODL::PmodlNew(8, rgbrv, 12, rgbrf);
}

// Same cube as _PmodlCube, but every face has its own 4 vertices with UVs (0..0.999, image row 0 at the top), so the
// whole picture appears on each face. Positions and faces (and so silhouette, depth and occlusion) are identical.
static PMODL _PmodlCubeTex(double r)
{
    BRV rgbrv[24];
    BRF rgbrf[12];
    ClearPb(rgbrv, SIZEOF(rgbrv));
    ClearPb(rgbrf, SIZEOF(rgbrf));
    // each quad: the 4 corner indices of the 8-vertex cube (bit0 = +x, bit1 = +y, bit2 = +z) and its two triangles
    static const int rgq[6][4] = {{0, 1, 2, 3}, {4, 5, 6, 7}, {0, 1, 4, 5}, {2, 3, 6, 7}, {0, 2, 4, 6}, {1, 3, 5, 7}};
    static const uint16_t rgf[12][3] = {{0, 2, 1}, {1, 2, 3}, {4, 5, 6}, {5, 7, 6}, {0, 1, 4}, {1, 5, 4},
                                        {2, 6, 3}, {3, 6, 7}, {0, 4, 2}, {2, 4, 6}, {1, 3, 5}, {3, 7, 5}};
    const double hi = 0.999;
    for (int q = 0; q < 6; q++)
        for (int k = 0; k < 4; k++)
        {
            int i = rgq[q][k], v = q * 4 + k;
            bool fx = (i & 1) != 0, fy = (i & 2) != 0, fz = (i & 4) != 0;
            rgbrv[v].p.v[0] = BrFloatToScalar(fx ? r : -r);
            rgbrv[v].p.v[1] = BrFloatToScalar(fy ? 2 * r : 0);
            rgbrv[v].p.v[2] = BrFloatToScalar(fz ? r : -r);
            double u, w;
            switch (q)
            {
            case 0: // z = -r, seen from behind: x mirrored
                u = fx ? 0.0 : hi;
                w = fy ? 0.0 : hi;
                break;
            case 1: // z = +r, the face the camera sees: x to the right
                u = fx ? hi : 0.0;
                w = fy ? 0.0 : hi;
                break;
            case 2: // y = 0 (bottom)
            case 3: // y = 2r (top)
                u = fx ? hi : 0.0;
                w = fz ? 0.0 : hi;
                break;
            case 4: // x = -r: right-hand direction is +z
                u = fz ? hi : 0.0;
                w = fy ? 0.0 : hi;
                break;
            default: // x = +r: right-hand direction is -z
                u = fz ? 0.0 : hi;
                w = fy ? 0.0 : hi;
                break;
            }
            rgbrv[v].map.v[0] = BrFloatToScalar(u);
            rgbrv[v].map.v[1] = BrFloatToScalar(w);
        }
    // quad q uses new vertices q*4 .. q*4+3 in the order of rgq[q]; map the old triangle indices through it
    for (int t = 0; t < 12; t++)
    {
        int q = t / 2;
        for (int j = 0; j < 3; j++)
        {
            int old = rgf[t][j], pos = 0;
            for (int k = 0; k < 4; k++)
                if (rgq[q][k] == old)
                    pos = k;
            rgbrf[t].vertices[j] = (uint16_t)(q * 4 + pos);
        }
        rgbrf[t].smoothing = 0;
    }
    return MODL::PmodlNew(24, rgbrv, 12, rgbrf);
}
// Sprite facing the camera (+z), w x h world units, bottom centre at the origin, both sides, UV 0..0.999 (image row 0 on top).
// Same construction as the cut-outs of secondtake_assemble.cpp. dyDrop lowers the sprite: the engine's perspective put the feet
// of a 4-unit sprite about 0.5 unit above the floor line where the cube stood (CI run 47099282540), so the feet are put back on it.
static PMODL _PmodlSprite(double w, double h, double dyDrop)
{
    BRV rgbrv[4];
    BRF rgbrf[4];
    ClearPb(rgbrv, SIZEOF(rgbrv));
    ClearPb(rgbrf, SIZEOF(rgbrf));
    for (int i = 0; i < 4; i++)
    {
        rgbrv[i].p.v[0] = BrFloatToScalar((i & 1) ? w / 2 : -w / 2);
        rgbrv[i].p.v[1] = BrFloatToScalar(((i & 2) ? h : 0) - dyDrop);
        rgbrv[i].map.v[0] = BrFloatToScalar((i & 1) ? 0.999 : 0.0);
        rgbrv[i].map.v[1] = BrFloatToScalar((i & 2) ? 0.0 : 0.999);
    }
    static const uint16_t rgf[4][3] = {{0, 1, 3}, {0, 3, 2}, {0, 3, 1}, {0, 2, 3}};
    for (int i = 0; i < 4; i++)
        for (int j = 0; j < 3; j++)
            rgbrf[i].vertices[j] = rgf[i][j];
    return MODL::PmodlNew(4, rgbrv, 4, rgbrf);
}
static bool _FWriteBmdlDisk(PCFL pcfl, PMODL pmodl, CNO cno)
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
    fprintf(stderr, "secondtake: bmdl %d verts %d faces radius %.3f\n", (int)cver, (int)cfac,
            BrScalarToFloat(pbmdl->radius));
    FreePpv((void **)&pb);
    return fOk;
}

static bool _FBuildTmpl(PCFL pcfl, int32_t cnoTmpl)
{
    CNO cno, cnoCmtl, cnoActn;
    STN stn;
    TMPLF tmplf;
    ClearPb(&tmplf, SIZEOF(tmplf));
    tmplf.bo = kboCur;
    tmplf.osk = koskCur;
    if (!pcfl->FPutPv(&tmplf, SIZEOF(tmplf), kctgTmpl, cnoTmpl))
        return false;
    stn.SetSz(PszLit("Second Take Cube"));
    pcfl->FSetName(kctgTmpl, cnoTmpl, &stn);
    // GLPI: one body part, no parent. GLBS: body part 0 in set 0.
    int16_t swNil = ivNil, swZero = 0;
    PGL pgl = GL::PglNew(SIZEOF(int16_t));
    pgl->FAdd(&swNil);
    if (!_FAddGl(pcfl, pgl, kctgGlpi, &cno) || !pcfl->FAdoptChild(kctgTmpl, cnoTmpl, kctgGlpi, cno, 0))
        return false;
    ReleasePpo(&pgl);
    pgl = GL::PglNew(SIZEOF(int16_t));
    pgl->FAdd(&swZero);
    if (!_FAddGl(pcfl, pgl, kctgGlbs, &cno) || !pcfl->FAdoptChild(kctgTmpl, cnoTmpl, kctgGlbs, cno, 0))
        return false;
    ReleasePpo(&pgl);
    // GGCM: set 0 has one custom material, cmid 0
    PGG pgg = GG::PggNew(SIZEOF(int32_t));
    int32_t ccmid = 1, cmid = 0;
    pgg->FAdd(SIZEOF(int32_t), pvNil, &cmid, &ccmid);
    if (!_FAddGg(pcfl, pgg, kctgGgcm, &cno) || !pcfl->FAdoptChild(kctgTmpl, cnoTmpl, kctgGgcm, cno, 0))
        return false;
    ReleasePpo(&pgg);
    // CMTL chid 0 (set 0) -> MTRL chid 0 (body part 0), orange-red ramp
    CMTLF cmtlf = {kboCur, koskCur, 0};
    if (!pcfl->FAddPv(&cmtlf, SIZEOF(cmtlf), kctgCmtl, &cnoCmtl) ||
        !pcfl->FAdoptChild(kctgTmpl, cnoTmpl, kctgCmtl, cnoCmtl, 0))
        return false;
    stn.SetSz(PszLit("Cube"));
    pcfl->FSetName(kctgCmtl, cnoCmtl, &stn);
    const char *pszActorBmp = getenv("SECONDTAKE_ACTOR_BMP");
    const char *pszShape = getenv("SECONDTAKE_ACTOR_SHAPE");
    bool fBillboard = pszActorBmp != nullptr && pszShape != nullptr && strcmp(pszShape, "billboard") == 0;
    PMTRL pmtrl = pvNil;
    if (pszActorBmp != nullptr)
    {
        FNI fniTex;
        STN stnTex;
        stnTex.SetSz(pszActorBmp);
        PGL pglclrTex = GPT::PglclrGetPalette();
        if (fniTex.FBuildFromPath(&stnTex) && pglclrTex != pvNil)
            pmtrl = MTRL::PmtrlNewFromBmp(&fniTex, fBillboard ? pvNil : pglclrTex); // billboard: indices as they are (0 = transparent)
        ReleasePpo(&pglclrTex);
        if (pmtrl == pvNil)
        {
            fprintf(stderr, "secondtake: SECONDTAKE_ACTOR_BMP unusable (need 8-bit uncompressed BMP, power-of-two sides)\n");
            return false;
        }
    }
    else
        pmtrl = MTRL::PmtrlNew();
    if (pmtrl == pvNil || !pmtrl->FWrite(pcfl, kctgMtrl, &cno) ||
        !pcfl->FAdoptChild(kctgCmtl, cnoCmtl, kctgMtrl, cno, 0))
        return false;
    ReleasePpo(&pmtrl);
    // BMDL chid 0
    PMODL pmodl = fBillboard ? _PmodlSprite(4.0, 4.0, 0.45) : pszActorBmp != nullptr ? _PmodlCubeTex(0.6) : _PmodlCube(0.6);
    if (pmodl == pvNil)
        return false;
    // MODL::FWrite copies in-memory br_face (pointer-sized material field) while MODL::_FInit reads
    // the 32-byte on-disk BRFF, so on 64-bit builds faces come back shifted. Write the on-disk layout.
    cno = cnoTmpl; // any free cno for kctgBmdl
    if (!_FWriteBmdlDisk(pcfl, pmodl, cno) || !pcfl->FAdoptChild(kctgTmpl, cnoTmpl, kctgBmdl, cno, 0))
        return false;
    ReleasePpo(&pmodl);
    // ACTN chid 0: one cel, step 0.5 per frame (route speed 3 units/s at 6 fps)
    ACTNF actnf = {kboCur, koskCur, 0};
    if (!pcfl->FAddPv(&actnf, SIZEOF(actnf), kctgActn, &cnoActn) ||
        !pcfl->FAdoptChild(kctgTmpl, cnoTmpl, kctgActn, cnoActn, 0))
        return false;
    stn.SetSz(PszLit("Glide"));
    pcfl->FSetName(kctgActn, cnoActn, &stn);
    pgg = GG::PggNew(SIZEOF(CEL));
    CEL cel = {(CHID)ivNil, BR_SCALAR(0.5)};
    CPS cps = {0, 0};
    pgg->FAdd(SIZEOF(CPS), pvNil, &cps, &cel);
    if (!_FAddGg(pcfl, pgg, kctgGgcl, &cno) || !pcfl->FAdoptChild(kctgActn, cnoActn, kctgGgcl, cno, 0))
        return false;
    ReleasePpo(&pgg);
    pgl = GL::PglNew(SIZEOF(BMAT34));
    BMAT34 bmat;
    _SetIdentity(&bmat);
    pgl->FAdd(&bmat);
    if (!_FAddGl(pcfl, pgl, kctgGlxf, &cno) || !pcfl->FAdoptChild(kctgActn, cnoActn, kctgGlxf, cno, 0))
        return false;
    ReleasePpo(&pgl);
    if (pszActorBmp != nullptr)
        fprintf(stderr, "secondtake: actor texture applied from %s (%s)\n", pszActorBmp, fBillboard ? "billboard" : "cube");
    fprintf(stderr, "secondtake: tmpl 0x%x built\n", (unsigned)cnoTmpl);
    return true;
}

static bool _FBuildContent(const char *pszOut)
{
    STN stn;
    FNI fni;
    stn.SetSz(pszOut);
    if (!fni.FBuildFromPath(&stn))
        return false;
    PCFL pcfl = CFL::PcflCreate(&fni, fcflNil);
    if (pcfl == pvNil)
        return false;
    bool fOk = _FBuildBkgd(pcfl, kcnoStBkgd, 1, "Second Take Column") && _FBuildTmpl(pcfl, kcnoStTmpl) &&
               pcfl->FSave(KLCONST4('C', 'H', 'M', 'P'));
    ReleasePpo(&pcfl);
    return fOk;
}

static bool _FDumpBkgd(PMVIE pmvie, const char *pszOut)
{
    if (!pmvie->FSwitchScen(0) || pmvie->Pscen()->Pbkgd() == pvNil)
        return false;
    PBKGD pbkgd = pmvie->Pscen()->Pbkgd();
    PCFL pcfl = pbkgd->Pcrf()->Pcfl();
    KID kidCam, kidZ;
    BLCK blck;
    if (!pcfl->FGetKidChidCtg(pbkgd->Ctg(), pbkgd->Cno(), pbkgd->Icam(), kctgCam, &kidCam) ||
        !pcfl->FFind(kidCam.cki.ctg, kidCam.cki.cno, &blck) || !blck.FUnpackData())
        return false;
    CAM cam;
    blck.FReadRgb(&cam, SIZEOF(CAM), 0);
    if (!pcfl->FGetKidChidCtg(kidCam.cki.ctg, kidCam.cki.cno, 0, kctgZbmp, &kidZ) ||
        !pcfl->FFind(kidZ.cki.ctg, kidZ.cki.cno, &blck) || !blck.FUnpackData())
        return false;
    FILE *pf = fopen(pszOut, "wb");
    if (pf == nullptr)
        return false;
    fprintf(pf, "hither %.6f yon %.6f fov %d\nmat", BrScalarToFloat(cam.zrHither), BrScalarToFloat(cam.zrYon),
            (int)cam.aFov);
    for (int i = 0; i < 4; i++)
        for (int j = 0; j < 3; j++)
            fprintf(pf, " %.6f", BrScalarToFloat(cam.bmat34Cam.m[i][j]));
    int32_t cb = blck.Cb();
    fprintf(pf, "\nzbmp %d\n", (int)cb);
    uint8_t *pb = pvNil;
    if (FAllocPv((void **)&pb, cb, fmemClear, mprNormal) && blck.FReadRgb(pb, cb, 0))
        fwrite(pb, 1, cb, pf);
    FreePpv((void **)&pb);
    fclose(pf);
    return true;
}

// SECONDTAKE_NEW="bkgdcno:x0:z0:dx:dz:nfrm[:tail]" (hex cno). The movie gets one scene with our background,
// camera 0, and the cube recorded along a straight line from (x0, 0, z0): nfrm frames of (dx, dz).
static bool _FNewMovie(PMCC pmcc, const char *pszSpec, const char *pszOut)
{
    unsigned cnoBkgd = 0;
    double x0, z0, dx, dz;
    int nfrm, ctail = 0;
    if (sscanf(pszSpec, "%x:%lf:%lf:%lf:%lf:%d:%d", &cnoBkgd, &x0, &z0, &dx, &dz, &nfrm, &ctail) < 6)
        return false;
    PMVIE pmvie = MVIE::PmvieNew(vpapp->FSlowCPU(), pmcc);
    if (pmvie == pvNil)
        return false;
    TAG tag;
    ClearPb(&tag, SIZEOF(tag));
    tag.sid = ksidSecondTake;
    tag.ctg = kctgBkgd;
    tag.cno = cnoBkgd;
    bool fOk = pmvie->FAddScen(&tag);
    fprintf(stderr, "secondtake: FAddScen %d\n", (int)fOk);
    TAG tagTmpl;
    ClearPb(&tagTmpl, SIZEOF(tagTmpl));
    tagTmpl.sid = ksidSecondTake;
    tagTmpl.ctg = kctgTmpl;
    tagTmpl.cno = kcnoStTmpl;
    fOk = fOk && pmvie->FInsActr(&tagTmpl);
    fprintf(stderr, "secondtake: FInsActr %d\n", (int)fOk);
    PACTR pactr = fOk ? pmvie->Pscen()->PactrSelected() : pvNil;
    if (pactr == pvNil)
    {
        ReleasePpo(&pmvie);
        return false;
    }
    // Place at start point, then record nfrm steps.
    BRS xr, yr, zr;
    pactr->GetXyzWorldInspect(&xr, &yr, &zr);
    fprintf(stderr, "secondtake: placed at %.3f %.3f %.3f\n", BrScalarToFloat(xr), BrScalarToFloat(yr), BrScalarToFloat(zr));
    bool fMoved;
    fOk = pactr->FMoveRoute(BrsSub(BrFloatToScalar(x0), xr), rZero, BrsSub(BrFloatToScalar(z0), zr), &fMoved,
                            fmafEntireSubrte);
    pactr->GetXyzWorldInspect(&xr, &yr, &zr);
    fprintf(stderr, "secondtake: start at %.3f %.3f %.3f (move ok=%d)\n", BrScalarToFloat(xr), BrScalarToFloat(yr),
            BrScalarToFloat(zr), (int)fOk);
    PACTR pactrRestore = pvNil;
    fOk = fOk && pactr->FDup(&pactrRestore);
    uint32_t ts = 1000;
    fOk = fOk && pactr->FBeginRecord(ts, fTrue, pactrRestore);
    // FRecordMove smooths the delta as (previous + 2 * new) / 3 and inserts one route point of the template
    // step (0.5) per call when the smoothed delta is at least one step. Feed 1.0 per frame along (dx, dz).
    double len = sqrt(dx * dx + dz * dz);
    if (len <= 0)
        len = 1;
    int cLonger = 0;
    for (int i = 0; fOk && i < nfrm; i++)
    {
        bool fLonger, fStep;
        ts += kdtsSecond / kfps;
        fOk = pactr->FRecordMove(BrFloatToScalar(dx / len), rZero, BrFloatToScalar(dz / len), fmafNil, ts, &fLonger,
                                 &fStep, pactrRestore);
        cLonger += fLonger ? 1 : 0;
    }
    fprintf(stderr, "secondtake: route points added %d\n", cLonger);
    // Tail: frames where the cube stands still at the end of the route, so a later pause can push the
    // remaining motion into the scene instead of cutting it. FRecordMove adds a frame without a route
    // point when the delta is below one step and at least kdtsThreshRte has passed since the last insert.
    int cTail = 0;
    for (int i = 0; fOk && i < ctail; i++)
    {
        bool fLonger, fStep;
        ts += kdtsThreshRte + 1;
        fOk = pactr->FRecordMove(rZero, rZero, rZero, fmafNil, ts, &fLonger, &fStep, pactrRestore);
        cTail += fLonger ? 1 : 0; // pfStepFrm: frame advanced
    }
    fprintf(stderr, "secondtake: tail frames added %d of %d\n", cTail, ctail);
    fOk = fOk && pactr->FEndRecord(fTrue, pactrRestore);
    ReleasePpo(&pactrRestore);
    fprintf(stderr, "secondtake: recorded %d frames ok=%d scene frames %d..%d\n", nfrm, (int)fOk,
            (int)pmvie->Pscen()->NfrmFirst(), (int)pmvie->Pscen()->NfrmLast());
    STN stn;
    FNI fni;
    stn.SetSz(pszOut);
    fOk = fOk && fni.FBuildFromPath(&stn) && pmvie->FSaveToFni(&fni, fFalse);
    fprintf(stderr, "secondtake: new movie saved %d\n", (int)fOk);
    ReleasePpo(&pmvie);
    return fOk;
}

bool SecondTakeContent(STDIO *pstdio, int32_t *plwExit)
{
    return SecondTakeContentMcc(pstdio->Pmvie()->Pmcc(), pstdio->Pmvie(), plwExit);
}

bool SecondTakeContentMcc(PMCC pmcc, PMVIE pmvie, int32_t *plwExit)
{
    const char *pszBuild = getenv("SECONDTAKE_BUILD");
    const char *pszNew = getenv("SECONDTAKE_NEW");
    const char *pszDumpBkgd = getenv("SECONDTAKE_DUMP_BKGD");
    if (pszBuild == nullptr && pszNew == nullptr && pszDumpBkgd == nullptr)
        return false;
    *plwExit = 1;
    if (pszDumpBkgd == nullptr)
        vpers->Clear(); // boot document (-A <nonexistent>) is not used by build/new; drop its open error
    if (pszBuild != nullptr && !_FBuildContent(pszBuild))
    {
        fprintf(stderr, "secondtake: build failed\n");
        return true;
    }
    if (pszDumpBkgd != nullptr && (pmvie == pvNil || !_FDumpBkgd(pmvie, pszDumpBkgd)))
    {
        fprintf(stderr, "secondtake: dump bkgd failed\n");
        return true;
    }
    if (pszNew != nullptr)
    {
        const char *pszOut = getenv("SECONDTAKE_OUT");
        if (pszOut == nullptr || !_FNewMovie(pmcc, pszNew, pszOut))
        {
            fprintf(stderr, "secondtake: new movie failed\n");
            return true;
        }
    }
    *plwExit = 0;
    return true;
}
