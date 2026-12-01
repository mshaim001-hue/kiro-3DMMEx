/* Second Take headless mode: no shared/building/studio resources, no UI. See inc/secondtake.h. */
#include "studio.h"
#include "secondtake.h"
#include <cstdio>
#include <cstdlib>

ASSERTNAME

// Same as BWLD::FWriteBmp (debug-only) but available in release builds.
static bool _FWriteFrame(PMVIE pmvie, PFNI pfni)
{
    PGPT pgpt = pmvie->Pbwld()->PgptWorkingInspect();
    PGL pglclr = GPT::PglclrGetPalette();
    RC rc;
    bool fOk = false;
    if (pgpt != pvNil && pglclr != pvNil)
    {
        uint8_t *prgb = pgpt->PrgbLockPixels(&rc);
        fOk = FWriteBitmap(pfni, prgb, pglclr, rc.Dxp(), rc.Dyp());
        pgpt->Unlock();
    }
    ReleasePpo(&pglclr);
    return fOk;
}

static bool _FRenderFrames(PMVIE pmvie)
{
    int32_t ifrm = 0;
    for (int32_t iscen = 0; iscen < pmvie->Cscen(); iscen++)
    {
        if (!pmvie->FSwitchScen(iscen))
            return false;
        PSCEN pscen = pmvie->Pscen();
        for (int32_t nfrm = pscen->NfrmFirst(); nfrm <= pscen->NfrmLast(); nfrm++)
        {
            if (!pscen->FGotoFrm(nfrm))
                return false;
            pmvie->Pbwld()->MarkDirty(); // full redraw: the text overlay must not persist into the next frame
            pmvie->Pbwld()->Render();
            SecondTakeDrawText(pmvie);
            STN stn;
            FNI fni;
            if (!stn.FFormatSz(PszLit("cel%04d.dib"), ifrm++) || !fni.FBuildFromPath(&stn) ||
                !_FWriteFrame(pmvie, &fni))
                return false;
        }
    }
    fprintf(stderr, "secondtake: headless rendered %d frames\n", (int)ifrm);
    return true;
}

int32_t SecondTakeHeadless(FNI *pfniDoc)
{
    int32_t lwExit = 1;
    // BRender is started lazily by the first BWLD (bren/bwld.cpp BWLD::_FInit); in the studio that happens when the
    // movie is created. Here materials can be created before any movie, so start it explicitly.
    PBWLD pbwldInit = BWLD::PbwldNew(kdxpWorkspace, kdypWorkspace, fFalse, fFalse);
    PMCC pmcc = NewObj MCC(kdxpWorkspace, kdypWorkspace, kcbStudioCache);
    if (pmcc == pvNil || pbwldInit == pvNil)
        return 1;
    if (getenv("SECONDTAKE_DUMP_PALETTE") != pvNil)
    {
        // the engine palette as "r g b" lines, so external art can be mapped to exact palette indices
        PGL pglclr = GPT::PglclrGetPalette();
        FILE *pf = fopen(getenv("SECONDTAKE_DUMP_PALETTE"), "w");
        for (int32_t i = 0; pf != nullptr && pglclr != pvNil && i < pglclr->IvMac(); i++)
        {
            CLR clr;
            pglclr->Get(i, &clr);
            fprintf(pf, "%d %d %d\n", clr.bRed, clr.bGreen, clr.bBlue);
        }
        if (pf != nullptr)
            fclose(pf);
        ReleasePpo(&pglclr);
        if (getenv("SECONDTAKE_ASSEMBLE") == pvNil)
        {
            ReleasePpo(&pmcc);
            ReleasePpo(&pbwldInit);
            return pf != nullptr ? 0 : 1;
        }
    }
    if (getenv("SECONDTAKE_ASSEMBLE") != pvNil)
    {
        vpers->Clear();
        lwExit = SecondTakeAssemble(pmcc, getenv("SECONDTAKE_ASSEMBLE")) ? 0 : 1;
        ReleasePpo(&pmcc);
        ReleasePpo(&pbwldInit);
        return lwExit;
    }
    if (getenv("SECONDTAKE_BUILD") != pvNil || getenv("SECONDTAKE_NEW") != pvNil)
    {
        vpers->Clear();
        SecondTakeContentMcc(pmcc, pvNil, &lwExit);
        ReleasePpo(&pmcc);
        ReleasePpo(&pbwldInit);
        return lwExit;
    }
    PMVIE pmvie = (pfniDoc->Ftg() == ftgNil) ? pvNil : MVIE::PmvieNew(vpapp->FSlowCPU(), pmcc, pfniDoc, cnoNil);
    if (pmvie == pvNil)
    {
        fprintf(stderr, "secondtake: headless could not open the movie\n");
        ReleasePpo(&pmcc);
        ReleasePpo(&pbwldInit);
        return 1;
    }
    lwExit = 0;
    if (getenv("SECONDTAKE_EDIT") != pvNil || getenv("SECONDTAKE_DUMP_EVENTS") != pvNil)
        SecondTakeRunMovie(pmvie, &lwExit);
    if (lwExit == 0 && getenv("SECONDTAKE_DUMP_FRAMES") != pvNil && !_FRenderFrames(pmvie))
        lwExit = 1;
    ReleasePpo(&pmvie);
    ReleasePpo(&pmcc);
    ReleasePpo(&pbwldInit);
    return lwExit;
}
