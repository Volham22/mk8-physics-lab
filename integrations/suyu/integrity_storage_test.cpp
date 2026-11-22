// SPDX-License-Identifier: GPL-2.0-or-later
#include <array>

#include <catch2/catch_test_macros.hpp>

#include "core/file_sys/fssystem/fssystem_hierarchical_integrity_verification_storage.h"
#include "core/file_sys/vfs/vfs_vector.h"

TEST_CASE("Integrity storage uses its dedicated data slot for short trees", "[core]") {
    using FileSys::ArrayVfsFile;
    using Verification = FileSys::HierarchicalIntegrityVerificationStorage;

    std::array<u8, 32> hash_bytes{};
    std::array<u8, 32> data_bytes{};
    data_bytes[0] = 0x42;
    for (const u32 layers : {2U, 4U, 7U}) {
        CAPTURE(layers);
        FileSys::HierarchicalIntegrityVerificationInformation info{};
        info.max_layers = layers;
        for (u32 level = 0; level < layers - 1; ++level) {
            info.info[level].size = data_bytes.size();
            info.info[level].block_order = 5;
        }
        Verification::HierarchicalStorageInformation storage;
        storage.SetMasterHashStorage(std::make_shared<ArrayVfsFile<32>>(hash_bytes));
        for (u32 level = 1; level < layers - 1; ++level) {
            storage[static_cast<s32>(level)] = std::make_shared<ArrayVfsFile<32>>(hash_bytes);
        }
        storage.SetDataStorage(std::make_shared<ArrayVfsFile<32>>(data_bytes));

        Verification verification;
        REQUIRE(verification.Initialize(info, storage, 1, 1, 0).IsSuccess());
        REQUIRE(verification.GetSize() == data_bytes.size());
        std::array<u8, 32> result{};
        REQUIRE(verification.Read(result.data(), result.size(), 0) == result.size());
        REQUIRE(result == data_bytes);
    }
}
