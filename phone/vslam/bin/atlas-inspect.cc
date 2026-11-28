// Read-only map reload inspector. ORB-SLAM3 creates a fresh active map on load;
// export the largest retained map, not that empty new active map.
#include "System.h"
#include <iostream>
int main(int argc,char**argv){
 if(argc!=4){std::cerr<<"VOCAB SETTINGS OUT_EUROC\n";return 2;}
 ORB_SLAM3::System slam(argv[1],argv[2],ORB_SLAM3::System::MONOCULAR,false);
 slam.Shutdown();slam.SaveKeyFrameTrajectoryEuRoC(argv[3]);return 0;
}
