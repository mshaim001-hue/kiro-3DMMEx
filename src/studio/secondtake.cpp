/* Second Take: headless inspect / edit / save hooks. See inc/secondtake.h. */
#include "studio.h"
#include "secondtake.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

ASSERTNAME

static bool _FDumpEvents(PMVIE pmvie, const char *pszPath)
{
    FILE *pf = fopen(pszPath, "w");
    if (pf == nullptr)
        return false;
    fprintf(pf, "scenes %d\n", (int)pmvie->Cscen());
    for (int32_t iscen = 0; iscen < pmvie->Cscen(); iscen++)
    {
        if (!pmvie->FSwitchScen(iscen))
        {
            fclose(pf);
            return false;
        }
        PSCEN pscen = pmvie->Pscen();
        STN stnBkgd;
        int32_t icam = -1, ccam = -1;
        TAG tagBkgd;
        ClearPb(&tagBkgd, SIZEOF(tagBkgd));
        if (pscen->Pbkgd() != pvNil)
        {
            pscen->Pbkgd()->GetName(&stnBkgd);
            icam = pscen->Pbkgd()->Icam();
            ccam = pscen->Pbkgd()->Ccam();
        }
        pscen->FGetTagBkgd(&tagBkgd);
        fprintf(pf, "scene %d frames %d %d actors %d bkgd \"%s\" cno 0x%x cam %d/%d\n", (int)iscen,
                (int)pscen->NfrmFirst(), (int)pscen->NfrmLast(), (int)pscen->Cactr(), stnBkgd.Psz(),
                (unsigned)tagBkgd.cno, (int)icam, (int)ccam);
        PGL pgl = pscen->PglRollCall();
        for (int32_t iactr = 0; pgl != pvNil && iactr < pgl->IvMac(); iactr++)
        {
            PACTR pactr;
            pgl->Get(iactr, &pactr);
            STN stn;
            pactr->GetName(&stn);
            PGG pgg = pactr->PggaevInspect();
            PGL pglrpt = pactr->PglrptInspect();
            fprintf(pf, "actor %d arid %d name \"%s\" events %d rpts %d\n", (int)iactr, (int)pactr->Arid(), stn.Psz(),
                    pgg ? (int)pgg->IvMac() : -1, pglrpt ? (int)pglrpt->IvMac() : -1);
            for (int32_t i = 0; pglrpt != pvNil && i < pglrpt->IvMac(); i++)
            {
                RPT rpt;
                pglrpt->Get(i, &rpt);
                fprintf(pf, "  rpt %d xyz %.4f %.4f %.4f dwr %.4f\n", (int)i, BrScalarToFloat(rpt.xyz.dxr),
                        BrScalarToFloat(rpt.xyz.dyr), BrScalarToFloat(rpt.xyz.dzr), BrScalarToFloat(rpt.dwr));
            }
            for (int32_t i = 0; pgg != pvNil && i < pgg->IvMac(); i++)
            {
                AEV *paev = (AEV *)pgg->QvFixedGet(i);
                fprintf(pf, "  aev %d aet %d nfrm %d rtel %d %.4f %d\n", (int)i, (int)paev->aet, (int)paev->nfrm,
                        (int)paev->rtel.irpt, BrScalarToFloat(paev->rtel.dwrOffset), (int)paev->rtel.dnfrm);
            }
        }
    }
    fclose(pf);
    return true;
}

static PACTR _PactrIndex(PSCEN pscen, int32_t iactr)
{
    PGL pgl = pscen->PglRollCall();
    if (pgl == pvNil || iactr < 0 || iactr >= pgl->IvMac())
        return pvNil;
    PACTR pactr;
    pgl->Get(iactr, &pactr);
    return pactr;
}

static void _Trace(const char *psz, PACTR pactr)
{
    int32_t iaev, nfrm;
    RTEL rtel;
    pactr->GetCurInspect(&iaev, &rtel, &nfrm);
    PGG pgg = pactr->PggaevInspect();
    fprintf(stderr, "secondtake[%s]: nfrmCur %d iaevCur %d/%d rtelCur %d %.4f %d\n", psz, (int)nfrm, (int)iaev,
            (int)pgg->IvMac(), (int)rtel.irpt, BrScalarToFloat(rtel.dwrOffset), (int)rtel.dnfrm);
    for (int32_t i = (iaev > 2 ? iaev - 2 : 0); i < pgg->IvMac() && i < iaev + 3; i++)
    {
        AEV *paev = (AEV *)pgg->QvFixedGet(i);
        fprintf(stderr, "    aev %d aet %d nfrm %d rtel %d %.4f %d\n", (int)i, (int)paev->aet, (int)paev->nfrm,
                (int)paev->rtel.irpt, BrScalarToFloat(paev->rtel.dwrOffset), (int)paev->rtel.dnfrm);
    }
}

static bool _FGoto(PSCEN pscen, int32_t nfrm)
{
    if (nfrm < pscen->NfrmFirst() || nfrm > pscen->NfrmLast())
    {
        fprintf(stderr, "secondtake: frame %d outside scene [%d,%d]\n", (int)nfrm, (int)pscen->NfrmFirst(),
                (int)pscen->NfrmLast());
        return false;
    }
    return pscen->FGotoFrm(nfrm);
}

static bool _FApplyOp(PMVIE pmvie, const std::string &op)
{
    std::vector<std::string> v;
    size_t start = 0, pos;
    while ((pos = op.find(':', start)) != std::string::npos)
    {
        v.push_back(op.substr(start, pos - start));
        start = pos + 1;
    }
    v.push_back(op.substr(start));
    if (v.size() < 2)
        return false;
    int32_t iscen = atoi(v[1].c_str());
    if (iscen < 0 || iscen >= pmvie->Cscen() || !pmvie->FSwitchScen(iscen))
    {
        fprintf(stderr, "secondtake: bad scene %d\n", (int)iscen);
        return false;
    }
    v.erase(v.begin() + 1);
    PSCEN pscen = pmvie->Pscen();
    if (v[0] == "move" && v.size() == 7)
    {
        int32_t iactr = atoi(v[1].c_str()), f1 = atoi(v[2].c_str()), f2 = atoi(v[3].c_str());
        BRS dx = BrFloatToScalar(atof(v[4].c_str())), dy = BrFloatToScalar(atof(v[5].c_str())),
            dz = BrFloatToScalar(atof(v[6].c_str()));
        PACTR pactr = _PactrIndex(pscen, iactr);
        if (pactr == pvNil || (f2 >= 0 && f2 <= f1))
            return false;
        bool fMoved;
        pscen->SelectActr(pactr);
        if (!_FGoto(pscen, f1))
            return false;
        _Trace("goto f1", pactr);
        if (!pactr->FMoveRoute(dx, dy, dz, &fMoved, fmafNil))
            return false;
        _Trace("moved f1", pactr);
        if (f2 >= 0)
        {
            if (!_FGoto(pscen, f2))
                return false;
            _Trace("goto f2", pactr);
            if (!pactr->FMoveRoute(-dx, -dy, -dz, &fMoved, fmafNil))
                return false;
            _Trace("moved f2", pactr);
        }
        fprintf(stderr, "secondtake: move actor %d [%d,%d) by %s %s %s\n", (int)iactr, (int)f1, (int)f2, v[4].c_str(),
                v[5].c_str(), v[6].c_str());
        return true;
    }
    if (v[0] == "wait" && v.size() == 4)
    {
        int32_t iactr = atoi(v[1].c_str()), f = atoi(v[2].c_str()), n = atoi(v[3].c_str());
        PACTR pactr = _PactrIndex(pscen, iactr);
        if (pactr == pvNil || n <= 0)
            return false;
        if (!_FGoto(pscen, f) || !pactr->FSetStep(rZero))
            return false;
        if (!_FGoto(pscen, f + n) || !pactr->FSetStep(kdwrNil))
            return false;
        fprintf(stderr, "secondtake: wait actor %d at %d for %d frames\n", (int)iactr, (int)f, (int)n);
        return true;
    }
    fprintf(stderr, "secondtake: bad op '%s'\n", op.c_str());
    return false;
}

bool SecondTakeRun(STDIO *pstdio, int32_t *plwExit)
{
    const char *pszDump = getenv("SECONDTAKE_DUMP_EVENTS");
    const char *pszEdit = getenv("SECONDTAKE_EDIT");
    const char *pszOut = getenv("SECONDTAKE_OUT");
    if (pszDump == nullptr && pszEdit == nullptr)
        return false;
    *plwExit = 1;
    PMVIE pmvie = (pstdio == pvNil) ? pvNil : pstdio->Pmvie();
    if (pmvie == pvNil)
    {
        fprintf(stderr, "secondtake: no movie loaded\n");
        return true;
    }
    if (pszEdit != nullptr)
    {
        if (pszOut == nullptr)
        {
            fprintf(stderr, "secondtake: SECONDTAKE_OUT is required with SECONDTAKE_EDIT\n");
            return true;
        }
        std::string ops(pszEdit);
        size_t start = 0, pos;
        do
        {
            pos = ops.find(';', start);
            std::string op = ops.substr(start, pos == std::string::npos ? std::string::npos : pos - start);
            if (!op.empty() && !_FApplyOp(pmvie, op))
            {
                fprintf(stderr, "secondtake: op failed: %s (nothing saved)\n", op.c_str());
                return true;
            }
            start = pos + 1;
        } while (pos != std::string::npos);
        STN stn;
        stn.SetSz(pszOut);
        FNI fni;
        if (!fni.FBuildFromPath(&stn) || !pmvie->FSaveToFni(&fni, fFalse))
        {
            fprintf(stderr, "secondtake: save failed: %s\n", pszOut);
            return true;
        }
        fprintf(stderr, "secondtake: saved %s\n", pszOut);
    }
    if (pszDump != nullptr && !_FDumpEvents(pmvie, pszDump))
    {
        fprintf(stderr, "secondtake: dump failed\n");
        return true;
    }
    *plwExit = 0;
    return true;
}
