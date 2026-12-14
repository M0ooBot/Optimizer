cmake_minimum_required(VERSION 3.20)
project(fw2_flow5_worker LANGUAGES CXX)

find_package(Qt6 REQUIRED COMPONENTS Core Xml)
set(FLOW5_SOURCE "" CACHE PATH "Pinned flow5 v7.58 source directory")
set(FLOW5_BUILD "" CACHE PATH "Out-of-tree qmake build of the pinned source")
add_executable(fw2_flow5_worker worker.cpp)
target_compile_features(fw2_flow5_worker PRIVATE cxx_std_20)
target_include_directories(fw2_flow5_worker PRIVATE
  "${FLOW5_SOURCE}/flow5-lib/api" "${FLOW5_SOURCE}/flow5-io-lib/api"
  "${FLOW5_SOURCE}/XFoil-lib" /usr/include/opencascade)
target_link_libraries(fw2_flow5_worker PRIVATE Qt6::Core Qt6::Xml
  "${FLOW5_BUILD}/flow5-io-lib/libflow5-io-lib.so"
  "${FLOW5_BUILD}/flow5-lib/libflow5-lib.so"
  "${FLOW5_BUILD}/XFoil-lib/libXFoil.so"
  TKernel)
