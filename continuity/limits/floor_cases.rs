// SPDX-License-Identifier: GPL-3.0-or-later
// Appended only to the scratch copy of the upstream tests::floor module.

#[test]
fn continuity_three_disputed_features() {
    let names = ["shaderInt8", "bresenhamLines", "shaderDrawParameters"];
    for small in [false, true] {
        for absent in 0..8 {
            let mut device = at_the_floor();
            let bits = [
                &mut device.features.vulkan12.shader_int8,
                &mut device.features.line_rasterization.bresenham_lines,
                &mut device.features.vulkan11.shader_draw_parameters,
            ];
            let mut expected = BTreeSet::new();
            for (i, bit) in bits.into_iter().enumerate() {
                assert_eq!(*bit, vk::TRUE);
                if absent & (1 << i) != 0 {
                    *bit = vk::FALSE;
                    expected.insert(names[i].to_owned());
                }
            }
            let decision = crate::floor::decide_under(&device, small);
            if expected.is_empty() {
                decision.expect("the reference fixture should meet both floors");
            } else {
                let missing = decision.unwrap_err().missing;
                let got: BTreeSet<_> = missing.into_iter().map(|item| match item {
                    Missing::Feature { member, .. } => member,
                    _ => panic!("unexpected failure outside the feature set"),
                }).collect();
                assert_eq!(got, expected);
            }
        }
    }
}

#[test]
fn continuity_null_descriptor_edges() {
    let limits = ["maxPerStageUpdateAfterBindResources", "maxUpdateAfterBindDescriptorsInAllPools"];
    for small in [false, true] {
        for nulls in [vk::FALSE, vk::TRUE] {
            for (stage, pool, sample) in [(393_224, 417_216, false), (8_388_608, u32::MAX, true)] {
                let mut device = at_the_floor();
                device.extensions.push(ash::ext::robustness2::NAME.to_owned());
                device.features.robustness2.null_descriptor = nulls;
                device.vulkan12.max_per_stage_update_after_bind_resources = stage;
                device.vulkan12.max_update_after_bind_descriptors_in_all_pools = pool;
                let decision = crate::floor::decide_under(&device, small);
                if sample || nulls == vk::TRUE {
                    decision.expect("the totals fit");
                } else {
                    let missing = decision.unwrap_err().missing;
                    assert_eq!(missing.len(), 2);
                    for (item, expected) in missing.into_iter().zip(limits) {
                        match item {
                            Missing::Limit { name, device, needed } => {
                                assert_eq!(name, expected);
                                assert_eq!(device + 1, needed);
                            }
                            _ => panic!("expected two descriptor limits"),
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn continuity_portability_subset() {
    assert_eq!(PORTABILITY.len(), 5);
    for small in [false, true] {
        let mut device = at_the_floor();
        crate::floor::decide_under(&device, small).unwrap();
        device.extensions.push(ash::khr::portability_subset::NAME.to_owned());
        let missing = crate::floor::decide_under(&device, small).unwrap_err().missing;
        assert_eq!(missing.len(), PORTABILITY.len());
        for (item, feature) in missing.into_iter().zip(PORTABILITY) {
            match item {
                Missing::Feature { member, .. } => assert_eq!(member, vulkan_name(feature.member)),
                _ => panic!("unexpected non-feature failure"),
            }
            *(feature.field)(&mut device.features) = vk::TRUE;
        }
        crate::floor::decide_under(&device, small).unwrap();
    }
}

#[test]
fn continuity_usable_buffer_types() {
    let device = at_the_floor();
    let caps = crate::floor::decide_under(&device, false).unwrap();
    let selected = choose(&caps.memory, u32::MAX).unwrap();
    // A controlled buffer mask, not an observed rejection on physical hardware.
    let without_shared = u32::MAX & !(1 << selected.shared);
    let missing = choose(&caps.memory, without_shared).unwrap_err();
    assert!(matches!(&missing[..], [Missing::MemoryType { .. }]));
}
