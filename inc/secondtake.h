/* Second Take: headless inspect / edit / save hooks for 3DMMEx (autoplay mode only). */
#ifndef SECONDTAKE_H
#define SECONDTAKE_H
class STDIO;
// Returns true if a Second Take action ran; the app should then quit with *plwExit.
// Environment:
//   SECONDTAKE_DUMP_EVENTS=<file>   write actor events and route points of every scene
//   SECONDTAKE_EDIT=<ops>           ';'-separated ops (S = scene index, A = actor index in roll call):
//        move:S:A:F1:F2:dx:dy:dz      offset actor A's route by (dx,dy,dz) from frame F1, undo at F2
//        wait:S:A:F:N               actor A stands still from frame F for N frames
//        rotate:S:A:F1:F2:xa:ya:za  rotate actor A (degrees, x then y then z) from F1; F2 >= 0 undoes it at F2, F2 < 0
//        keeps it pull:S:A:F1:F2:sx:sy:sz    scale actor A by (sx,sy,sz) (0.2..5) from F1; F2 >= 0 undoes it at F2, F2
//        < 0 keeps it
//   SECONDTAKE_OUT=<file.3mm>       save the edited movie here (never over the source)
bool SecondTakeRun(STDIO *pstdio, int32_t *plwExit);
// Own content build / new movie / background dump (src/studio/secondtake_content.cpp)
bool SecondTakeContent(STDIO *pstdio, int32_t *plwExit);
// Same, without the studio (headless mode).
class MCC;
class MVIE;
bool SecondTakeContentMcc(MCC *pmcc, MVIE *pmvie, int32_t *plwExit);
bool SecondTakeRunMovie(MVIE *pmvie, int32_t *plwExit);
// Headless mode (SECONDTAKE_HEADLESS=1): runs before the shared/building/studio resources are loaded.
// Build/new/edit/dump as above; SECONDTAKE_DUMP_FRAMES renders every frame with the engine (cel%04d.dib).
class FNI;
int32_t SecondTakeHeadless(FNI *pfniDoc);
// Multi-shot assembly from a spec (src/studio/secondtake_assemble.cpp) and the headless text overlay.
bool SecondTakeAssemble(MCC *pmcc, const char *pszSpec);
void SecondTakeDrawText(MVIE *pmvie);
#endif
