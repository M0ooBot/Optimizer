! Storage and independent oracle for the original fixed-format VELSUM routines.
module kernel_state
  implicit none
  integer, parameter :: limit = 1025, numax = 6, ndmax = 4, ngmax = 3
  integer :: nvor
  integer, parameter :: ncontrol = 3, ndesign = 2
  real, parameter :: sentinel = -12345.0
  real, allocatable :: wc_gam(:,:,:), wv_gam(:,:,:)
  real :: gam(limit), gam_u(limit,numax), gam_d(limit,ndmax), gam_g(limit,ngmax)
  real :: vc(3,limit), vv(3,limit), wc(3,limit), wv(3,limit)
  real :: wcsrd(3,limit), wvsrd(3,limit), wcsrd_u(3,limit,numax), wvsrd_u(3,limit,numax)
  real :: vc_u(3,limit,numax), vv_u(3,limit,numax), wc_u(3,limit,numax), wv_u(3,limit,numax)
  real :: vc_d(3,limit,ndmax), vv_d(3,limit,ndmax), wc_d(3,limit,ndmax), wv_d(3,limit,ndmax)
  real :: vc_g(3,limit,ngmax), vv_g(3,limit,ngmax), wc_g(3,limit,ngmax), wv_g(3,limit,ngmax)
  real :: vinf(3), wrot(3)
end module kernel_state

program verify_kernel
  use iso_fortran_env, only: int64
  use kernel_state
  implicit none
  integer, parameter :: sizes(*) = [1, 63, 64, 65, 129, limit]
  integer :: idx, i, j, k, checked, mismatches
  real :: source

  allocate(wc_gam(3,limit,limit), wv_gam(3,limit,limit))
  do idx = 1, size(sizes)
    nvor = sizes(idx)
    gam = 1.0
    do j = 1, numax
      gam_u(:,j) = scale(1.0, j)
    end do
    do j = 1, ndmax
      gam_d(:,j) = -scale(1.0, j)
    end do
    do j = 1, ngmax
      gam_g(:,j) = scale(1.0, -j)
    end do
    vinf = [1.0, 2.0, 3.0]
    wrot = [4.0, -5.0, 6.0]
    wcsrd_u = 1.0
    wvsrd_u = 2.0
    do j = 1, nvor
      select case (j)
      case (1)
        source = scale(1.0, 70)
      case (2)
        source = 3.0
      case (3)
        source = -scale(1.0, 70)
      case default
        source = real(j - 3)
      end select
      do i = 1, nvor
        do k = 1, 3
          wc_gam(k,i,j) = real(4*i + k)*source
          wv_gam(k,i,j) = -real(7*i + 2*k)*source
        end do
      end do
    end do
    call reset()
    call velsum_stock
    call check()
    if (mismatches /= 0) stop 'stock disagrees with the independent bitwise oracle'
    call reset()
    call velsum_private
    call check()
    if (mismatches /= 0) stop 'private disagrees with the independent bitwise oracle'
    write (*,'(A,I5,A,I8)') 'targets=', nvor, ' bitwise values matched per arm=', checked
    call reset()
    call velsum_reverse
    call check()
    if (nvor > 1 .and. mismatches /= 4*3*nvor*(1+numax+ncontrol+ndesign)) then
      stop 'reverse-order negative control did not change every active sum and total'
    end if
    write (*,'(A,I5,A,I8)') 'targets=', nvor, ' reversed-order bit differences=', mismatches
  end do
  print '(A)', 'VELSUM_KERNEL_PASS'

contains

  subroutine reset()
    vc = sentinel
    vv = sentinel
    vc_u = sentinel
    vv_u = sentinel
    vc_d = sentinel
    vv_d = sentinel
    vc_g = sentinel
    vv_g = sentinel
    wc = sentinel
    wv = sentinel
    wc_u = sentinel
    wv_u = sentinel
    wc_d = sentinel
    wv_d = sentinel
    wc_g = sentinel
    wv_g = sentinel
    wcsrd = sentinel
    wvsrd = sentinel
  end subroutine reset

  subroutine bits(actual, expected)
    real, intent(in) :: actual, expected
    checked = checked + 1
    if (transfer(actual, 0_int64) /= transfer(expected, 0_int64)) mismatches = mismatches + 1
  end subroutine bits

  subroutine check()
    integer :: t, component, channel
    real :: expected_c, expected_v, expected_factor, expected_u, expected_d, expected_g

    checked = 0
    mismatches = 0
    ! The first three sources cancel in ascending order, with source 2 rounded away.
    ! The remaining contributions use the closed form for 1 + 2 + ... + (nvor-3).
    expected_factor = real((nvor - 3)*(nvor - 2)/2)
    if (nvor == 1) expected_factor = scale(1.0, 70)
    do t = 1, nvor
      do component = 1, 3
        expected_c = real(4*t + component)*expected_factor
        expected_v = -real(7*t + 2*component)*expected_factor
        call bits(vc(component,t), expected_c)
        call bits(vv(component,t), expected_v)
        call bits(wcsrd(component,t), 11.0)
        call bits(wvsrd(component,t), 22.0)
        call bits(wc(component,t), expected_c + 11.0)
        call bits(wv(component,t), expected_v + 22.0)
        do channel = 1, numax
          expected_u = scale(1.0, channel)
          call bits(vc_u(component,t,channel), expected_c*expected_u)
          call bits(vv_u(component,t,channel), expected_v*expected_u)
          call bits(wc_u(component,t,channel), expected_c*expected_u + 1.0)
          call bits(wv_u(component,t,channel), expected_v*expected_u + 2.0)
        end do
        do channel = 1, ndmax
          expected_d = -scale(1.0, channel)
          if (channel > ncontrol) then
            call bits(vc_d(component,t,channel), sentinel)
            call bits(vv_d(component,t,channel), sentinel)
            call bits(wc_d(component,t,channel), sentinel)
            call bits(wv_d(component,t,channel), sentinel)
          else
            call bits(vc_d(component,t,channel), expected_c*expected_d)
            call bits(vv_d(component,t,channel), expected_v*expected_d)
            call bits(wc_d(component,t,channel), expected_c*expected_d)
            call bits(wv_d(component,t,channel), expected_v*expected_d)
          end if
        end do
        do channel = 1, ngmax
          expected_g = scale(1.0, -channel)
          if (channel > ndesign) then
            call bits(vc_g(component,t,channel), sentinel)
            call bits(vv_g(component,t,channel), sentinel)
            call bits(wc_g(component,t,channel), sentinel)
            call bits(wv_g(component,t,channel), sentinel)
          else
            call bits(vc_g(component,t,channel), expected_c*expected_g)
            call bits(vv_g(component,t,channel), expected_v*expected_g)
            call bits(wc_g(component,t,channel), expected_c*expected_g)
            call bits(wv_g(component,t,channel), expected_v*expected_g)
          end if
        end do
      end do
    end do
    if (nvor < limit) then
      call bits(vc(1,nvor+1), sentinel)
      call bits(vv(3,nvor+1), sentinel)
    end if
  end subroutine check
end program verify_kernel
