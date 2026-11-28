// SPDX-License-Identifier: BSD-3-Clause
#include <cmath>
#include <OgreCamera.h>
#include <OgreViewport.h>
#include <rviz_default_plugins/view_controllers/ortho/fixed_orientation_ortho_view_controller.hpp>
#include <rviz_common/viewport_mouse_event.hpp>
#include <rviz_common/properties/bool_property.hpp>
#include <rviz_common/properties/float_property.hpp>
#include <pluginlib/class_list_macros.hpp>

namespace mi6_rviz_controls {
class ReverseOrtho : public rviz_default_plugins::view_controllers::FixedOrientationOrthoViewController {
public:
  ReverseOrtho() {
    screen_rotation_ = new rviz_common::properties::BoolProperty(
      "Screen Space Rotation", true,
      "Rotate the map in the direction of the mouse around the view centre. "
      "Middle/Shift-left panning and wheel zoom retain their standard behaviour.", this);
  }
  void handleMouseEvent(rviz_common::ViewportMouseEvent &event) override {
    if (screen_rotation_->getBool() && event.type == QEvent::MouseMove &&
        event.left() && !event.shift()) {
      // Let the base class retain its drag/cursor state, without its horizontal
      // dx-to-angle rule. Coordinates are RViz viewport pixels, not desktop pixels.
      auto adjusted = event;
      adjusted.x = event.last_x;
      adjusted.y = event.last_y;
      FixedOrientationOrthoViewController::handleMouseEvent(adjusted);
      if (!dragging_) return;
      auto viewport = camera_->getViewport();
      const double cx = viewport->getActualWidth() * 0.5;
      const double cy = viewport->getActualHeight() * 0.5;
      const double ax = event.last_x - cx, ay = event.last_y - cy;
      const double bx = event.x - cx, by = event.y - cy;
      // The angle is undefined near the centre: ignore that short segment rather
      // than jump by 180 degrees. atan2(cross,dot) also handles the +/-pi seam.
      if (ax*ax + ay*ay >= 24*24 && bx*bx + by*by >= 24*24) {
        const double angle = std::atan2(ax*by - ay*bx, ax*bx + ay*by);
        // Screen Y points down: positive screen angle is clockwise. Positive
        // camera Z rotation also rotates the displayed XY map clockwise.
        angle_property_->add(static_cast<float>(angle));
        orientCamera();
        renderOnMove();
      }
      return;
    }
    FixedOrientationOrthoViewController::handleMouseEvent(event);
  }
private:
  rviz_common::properties::BoolProperty *screen_rotation_;
};
}
PLUGINLIB_EXPORT_CLASS(mi6_rviz_controls::ReverseOrtho, rviz_common::ViewController)
