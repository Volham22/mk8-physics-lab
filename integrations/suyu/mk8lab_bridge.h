// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <memory>

namespace Core {
class System;
}

namespace Mk8Lab {

class Bridge {
  public:
    Bridge(Core::System& system, const char* path, bool synthetic);
    ~Bridge();

  private:
    struct Impl;
    std::unique_ptr<Impl> impl;
};

} // namespace Mk8Lab
