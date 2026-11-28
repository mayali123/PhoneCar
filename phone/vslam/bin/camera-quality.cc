// Diagnostic only: actual ORB-SLAM3 extractor and two-view geometry, not a SLAM result.
#include "ORBextractor.h"
#include "CameraModels/Pinhole.h"
#include <opencv2/opencv.hpp>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#include <chrono>
#include <thread>
#include <iostream>
#include <algorithm>
#include <set>
#include <cstring>
bool readall(int fd,void* p,size_t n){size_t k=0;while(k<n){ssize_t r=recv(fd,(char*)p+k,n-k,0);if(r<=0)return false;k+=r;}return true;}
bool frame(const char* path,uint64_t &seq,double &stamp,cv::Mat &im){
 int fd=socket(AF_UNIX,SOCK_STREAM,0);sockaddr_un addr{};addr.sun_family=AF_UNIX;
 if(strlen(path)>=sizeof(addr.sun_path)){close(fd);return false;}strcpy(addr.sun_path,path);
 timeval tv{12,0};setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof(tv));
 if(connect(fd,(sockaddr*)&addr,sizeof(addr))<0){close(fd);return false;}
 uint32_t len=0;bool ok=send(fd,&seq,8,MSG_NOSIGNAL)==8&&readall(fd,&seq,8)&&readall(fd,&stamp,8)&&readall(fd,&len,4);
 if(!ok||len>4000000){close(fd);return false;}std::vector<uchar>b(len);ok=readall(fd,b.data(),len);close(fd);if(ok)im=cv::imdecode(b,0);return ok&&!im.empty();
}
int main(int argc,char**argv){
 if(argc!=4)return 2;cv::setNumThreads(1);cv::FileStorage f(argv[2],cv::FileStorage::READ);
 std::vector<float>p{(float)f["Camera1.fx"],(float)f["Camera1.fy"],(float)f["Camera1.cx"],(float)f["Camera1.cy"]};
 ORB_SLAM3::Pinhole camera(p);cv::Mat K=(cv::Mat_<float>(3,3)<<p[0],0,p[2],0,p[1],p[3],0,0,1);
 cv::Mat D=(cv::Mat_<float>(1,5)<<(float)f["Camera1.k1"],(float)f["Camera1.k2"],(float)f["Camera1.p1"],(float)f["Camera1.p2"],(float)f["Camera1.k3"]);
 ORB_SLAM3::ORBextractor extractor(5000,1.2,8,(int)f["ORBextractor.iniThFAST"],(int)f["ORBextractor.minThFAST"]);
 cv::BFMatcher matcher(cv::NORM_HAMMING);uint64_t seq=0;double start=0,refstamp=0;std::vector<cv::KeyPoint>reference;cv::Mat refdesc;
 for(int n=0;n<std::stoi(argv[3]);n++){
  cv::Mat im,desc;double stamp;if(!frame(argv[1],seq,stamp,im))return 3;if(!start)start=stamp;
  std::vector<cv::KeyPoint>keys;std::vector<int>lap{0,0};extractor(im,cv::Mat(),keys,desc,lap);
  std::vector<cv::Point2f>xy,und;for(auto&k:keys)xy.push_back(k.pt);if(!xy.empty())cv::undistortPoints(xy,und,K,D,cv::noArray(),K);for(size_t j=0;j<keys.size();j++)keys[j].pt=und[j];
  if(reference.empty()||stamp-refstamp>8){reference=keys;refdesc=desc.clone();refstamp=stamp;}
  std::vector<std::vector<cv::DMatch>>knn;if(!desc.empty()&&!refdesc.empty())matcher.knnMatch(refdesc,desc,knn,2);
  std::vector<int>matches(reference.size(),-1);std::set<int>used;std::vector<float>shifts;
  for(auto&v:knn)if(v.size()==2&&v[0].distance<.8*v[1].distance&&v[0].distance<70&&used.insert(v[0].trainIdx).second){auto&m=v[0];matches[m.queryIdx]=m.trainIdx;shifts.push_back(cv::norm(reference[m.queryIdx].pt-keys[m.trainIdx].pt));}
  std::sort(shifts.begin(),shifts.end());Sophus::SE3f T;std::vector<cv::Point3f>points;std::vector<bool>tri;bool reconstructed=false;
  if(shifts.size()>=100)reconstructed=camera.ReconstructWithTwoViews(reference,keys,matches,T,points,tri);
  std::cout<<"{\"diagnostic_only\":true,\"seconds\":"<<stamp-start<<",\"sequence\":"<<seq<<",\"features\":"<<keys.size()<<",\"reference_age\":"<<stamp-refstamp<<",\"ratio_matches\":"<<shifts.size()<<",\"median_pixel_shift\":"<<(shifts.empty()?0:shifts[shifts.size()/2])<<",\"two_view_reconstructed\":"<<(reconstructed?"true":"false")<<"}"<<std::endl;
  std::this_thread::sleep_for(std::chrono::milliseconds(350));
 }
}
