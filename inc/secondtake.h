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
//   SECONDTAKE_OUT=<file.3mm>       save the edited movie here (never over the source)
bool SecondTakeRun(STDIO *pstdio, int32_t *plwExit);
// Own content build / new movie / background dump (src/studio/secondtake_content.cpp)
bool SecondTakeContent(STDIO *pstdio, int32_t *plwExit);
#endif
