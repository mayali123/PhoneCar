// SPDX-License-Identifier: GPL-3.0-or-later
// ORB-SLAM3 runner: dataset validation or bounded latest-frame MJPEG input.
#include "System.h"
#include "MapPoint.h"
#include <opencv2/opencv.hpp>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#include <signal.h>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <chrono>
#include <thread>
#include <cstring>
#include <set>
#include <sstream>
static volatile sig_atomic_t stopping=0;
void stop(int){stopping=1;}
static double now(){return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();}
bool readall(int fd,void* p,size_t n){size_t got=0;while(got<n){ssize_t r=recv(fd,(char*)p+got,n-got,0);if(r<=0)return false;got+=r;}return true;}
bool frame(const std::string &path,uint64_t &seq,double &stamp,cv::Mat &im){
 int fd=socket(AF_UNIX,SOCK_STREAM,0);sockaddr_un addr{};addr.sun_family=AF_UNIX;
 if(path.size()>=sizeof(addr.sun_path)){close(fd);return false;}std::strcpy(addr.sun_path,path.c_str());
 timeval tv{12,0};setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof(tv));
 if(connect(fd,(sockaddr*)&addr,sizeof(addr))<0){close(fd);return false;}
 if(send(fd,&seq,8,MSG_NOSIGNAL)!=8){close(fd);return false;}
 uint32_t len=0;bool ok=readall(fd,&seq,8)&&readall(fd,&stamp,8)&&readall(fd,&len,4);
 if(!ok||len>4000000){close(fd);return false;}
 std::vector<uchar> jpeg(len);ok=readall(fd,jpeg.data(),len);close(fd);
 if(ok)im=cv::imdecode(jpeg,cv::IMREAD_GRAYSCALE);return ok&&!im.empty();
}
int main(int argc,char**argv){
 if(argc<7){std::cerr<<"Usage: mi6_mono VOCAB SETTINGS dataset|live SOURCE OUTDIR MAX_FRAMES [viewer]\n";return 2;}
 signal(SIGINT,stop);signal(SIGTERM,stop);cv::setNumThreads(2);
 const bool live=std::string(argv[3])=="live",viewer=argc>7&&std::string(argv[7])=="viewer";
 const std::string source=argv[4],out=argv[5];const int maxframes=std::stoi(argv[6]);
 cv::FileStorage settings(argv[2],cv::FileStorage::READ);int width=(int)settings["Camera.width"],height=(int)settings["Camera.height"];
 ORB_SLAM3::System slam(argv[1],argv[2],ORB_SLAM3::System::MONOCULAR,viewer);
 std::ifstream list;if(!live)list.open(source+"/rgb.txt");
 if(!live&&!list){std::cerr<<"Cannot open rgb.txt\n";slam.Shutdown();return 2;}
 std::ofstream poses(out+"/poses.jsonl"),tum(out+"/tracked.tum");tum<<std::fixed<<std::setprecision(9);
 int total=0,tracked=0,failures=0;uint64_t seq=0;double sum=0,begin=now();std::string line;
 while(!stopping&&(maxframes<=0||total<maxframes)){
  cv::Mat im;double stamp;
  if(live){if(!frame(source,seq,stamp,im)){if(++failures>=5)break;std::this_thread::sleep_for(std::chrono::milliseconds(200));continue;}failures=0;}
  else{if(!std::getline(list,line))break;if(line.empty()||line[0]=='#')continue;std::istringstream row(line);std::string path;if(!(row>>stamp>>path))continue;im=cv::imread(source+"/"+path,cv::IMREAD_GRAYSCALE);}
  if(im.empty()||im.cols!=width||im.rows!=height){std::cerr<<"Frame/config resolution mismatch\n";slam.Shutdown();return 3;}
  double start=now();Sophus::SE3f Tcw=slam.TrackMonocular(im,stamp);double ms=(now()-start)*1000;sum+=ms;int state=slam.GetTrackingState();if(!Tcw.matrix().allFinite()){state=4;Tcw=Sophus::SE3f();}total++;if(state==2)tracked++;
  Sophus::SE3f Twc=Tcw.inverse();auto xyz=Twc.translation();auto q=Twc.unit_quaternion();
  auto keys=slam.GetTrackedKeyPointsUn();
  auto mp=slam.GetTrackedMapPoints();std::set<ORB_SLAM3::MapPoint*> good;for(auto point:mp)if(point&&!point->isBad())good.insert(point);
  std::ostringstream status;status<<std::setprecision(17)<<"{\"mode\":\""<<(live?"live":"dataset")<<"\",\"run\":\""<<out<<"\",\"frame\":"<<total<<",\"sequence\":"<<seq<<",\"timestamp\":"<<stamp<<",\"state\":"<<state<<",\"tracked_frames\":"<<tracked<<",\"tracked_points\":"<<good.size()<<",\"keypoints\":"<<keys.size()<<",\"input_age_ms\":"<<(live?(start-stamp)*1000:0)<<",\"tracking_ms\":"<<ms<<",\"position\":["<<xyz.x()<<","<<xyz.y()<<","<<xyz.z()<<"],\"quaternion_xyzw\":["<<q.x()<<","<<q.y()<<","<<q.z()<<","<<q.w()<<"],\"scale\":\"arbitrary monocular units\"}";
  poses<<status.str()<<std::endl;{std::ofstream tmp(out+"/status.json.tmp");tmp<<status.str()<<std::endl;}rename((out+"/status.json.tmp").c_str(),(out+"/status.json").c_str());
  if(state==2)tum<<stamp<<" "<<xyz.x()<<" "<<xyz.y()<<" "<<xyz.z()<<" "<<q.x()<<" "<<q.y()<<" "<<q.z()<<" "<<q.w()<<std::endl;
  if(live && total%3==0){
   cv::Mat overlay;cv::cvtColor(im,overlay,cv::COLOR_GRAY2BGR);
   if(state==1)for(const auto &key:keys)cv::circle(overlay,key.pt,1,cv::Scalar(0,210,255),1);
   for(size_t j=0;j<keys.size()&&j<mp.size();j++)if(mp[j]&&!mp[j]->isBad())cv::circle(overlay,keys[j].pt,2,cv::Scalar(0,255,0),1);
   cv::putText(overlay,"ORB-SLAM3 state="+std::to_string(state)+" points="+std::to_string(good.size())+" keys="+std::to_string(keys.size()),cv::Point(12,28),cv::FONT_HERSHEY_SIMPLEX,.6,cv::Scalar(0,255,0),2);
   // A single current preview in RAM, never a saved video.
   cv::imwrite("/run/user/1000/mi6-vslam-preview.tmp.jpg",overlay,{cv::IMWRITE_JPEG_QUALITY,75});
   rename("/run/user/1000/mi6-vslam-preview.tmp.jpg","/run/user/1000/mi6-vslam-preview.jpg");
   std::ofstream points(out+"/points.json.tmp");points<<"[";bool first=true;
   for(auto point:good){auto v=point->GetWorldPos();if(!v.allFinite())continue;if(!first)points<<",";first=false;points<<"["<<v.x()<<","<<v.y()<<","<<v.z()<<"]";}points<<"]";points.close();
   rename((out+"/points.json.tmp").c_str(),(out+"/points.json").c_str());
  }
  if(total%30==0)std::cout<<status.str()<<std::endl;
 }
 slam.Shutdown();slam.SaveKeyFrameTrajectoryTUM(out+"/KeyFrameTrajectory.txt");
 std::ofstream result(out+"/summary.json");result<<"{\"frames\":"<<total<<",\"tracked_frames\":"<<tracked<<",\"mean_tracking_ms\":"<<(total?sum/total:0)<<",\"elapsed_seconds\":"<<now()-begin<<",\"live\":"<<(live?"true":"false")<<"}\n";
 return total>=20&&tracked>=10?0:4;
}
